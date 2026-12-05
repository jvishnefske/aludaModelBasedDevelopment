//! CI guard: every requirement in design-rust.md names a test that exists.
//!
//! Parses lines of the grammar
//! `- [ ] AL-<AREA>-<NN> <description> — <test_name>` (also `[x]`) and
//! asserts each `<test_name>` appears as `fn <test_name>` somewhere under
//! `crates/*/src` or `crates/*/tests`. Replaces the Python repo's
//! `assert True` ISO-26262 placeholder.

use std::fs;
use std::path::{Path, PathBuf};

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// Append the contents of every `.rs` file under `dir` (recursively).
fn collect_rust_sources(dir: &Path, out: &mut String) {
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            collect_rust_sources(&path, out);
        } else if path.extension().is_some_and(|ext| ext == "rs")
            && let Ok(src) = fs::read_to_string(&path)
        {
            out.push_str(&src);
            out.push('\n');
        }
    }
}

/// True if `fn <name>` occurs in `haystack` as a whole identifier.
fn defines_fn(haystack: &str, name: &str) -> bool {
    let needle = format!("fn {name}");
    let mut rest = haystack;
    while let Some(idx) = rest.find(&needle) {
        let after = &rest[idx + needle.len()..];
        let boundary = after
            .chars()
            .next()
            .is_none_or(|c| !(c.is_alphanumeric() || c == '_'));
        if boundary {
            return true;
        }
        rest = &rest[idx + needle.len()..];
    }
    false
}

#[test]
fn trace_every_requirement_has_a_test() {
    let root = repo_root();
    let design = fs::read_to_string(root.join("design-rust.md"))
        .expect("design-rust.md must exist at the repo root");

    let mut requirements: Vec<(String, String)> = Vec::new();
    for line in design.lines() {
        let Some(rest) = line
            .strip_prefix("- [ ] ")
            .or_else(|| line.strip_prefix("- [x] "))
        else {
            continue;
        };
        if !rest.starts_with("AL-") {
            continue;
        }
        let (req, test) = rest
            .rsplit_once(" \u{2014} ")
            .unwrap_or_else(|| panic!("traceability line missing ' — <test_name>': {line}"));
        let id = req.split_whitespace().next().unwrap_or_default();
        assert!(
            id.split('-').count() == 3,
            "requirement id {id:?} does not match AL-<AREA>-<NN>: {line}"
        );
        requirements.push((id.to_owned(), test.trim().to_owned()));
    }
    assert!(
        !requirements.is_empty(),
        "no traceability lines found in design-rust.md"
    );

    let mut haystack = String::new();
    let crates_dir = root.join("crates");
    let entries = fs::read_dir(&crates_dir).expect("crates/ must exist at the repo root");
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_dir() {
            continue;
        }
        collect_rust_sources(&path.join("src"), &mut haystack);
        collect_rust_sources(&path.join("tests"), &mut haystack);
    }

    let missing: Vec<String> = requirements
        .iter()
        .filter(|(_, test)| !defines_fn(&haystack, test))
        .map(|(id, test)| {
            format!("  {id} — fn {test} not found under crates/*/src or crates/*/tests")
        })
        .collect();
    assert!(
        missing.is_empty(),
        "requirements without a matching test:\n{}",
        missing.join("\n")
    );
}
