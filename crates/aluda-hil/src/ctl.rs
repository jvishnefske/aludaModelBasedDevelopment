//! `mwctl` as the rig drives it: one invocation, the `info` polling loops,
//! and the deploy verb sequence both rungs run.
//!
//! Deploy is middleware's product, and the deploy we test must be the one
//! an operator runs (`docs/fleet-rung.md` §5.1), so this module shells out
//! to the `mwctl` binary rather than linking its library. The cost is text
//! parsing: [`parse_info`] matches `mwctl info` lines.
//!
//! Everything here is transport-agnostic. The only thing that knows which
//! link is in use is [`CtlLink::prefix`], which [`Ctl::argv`] prepends.
//! That is what lets one [`run_deploy`] serve C5 and C6: the verb sequence
//! — `key new` → poll `info` → `trust claim` → `bind` → `upload --key
//! --start` → poll until `payload status: running` — is the same sequence
//! on both rungs, with claiming the one step C6 leaves out (it is refused
//! over the mesh by design; see [`DeployPlan::claim`]).

use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use crate::HilError;
use crate::binding::Binding;
use crate::link::CtlLink;

/// How long a deploy step may poll before giving up.
///
/// This, not `--timeout`, is what bounds a hung deploy: `--timeout` bounds
/// one query, this bounds the retry loop around it.
pub const POLL_BUDGET: Duration = Duration::from_secs(30);

/// How long to wait between `info` polls.
const POLL_PAUSE: Duration = Duration::from_millis(200);

/// What `mwctl info` reported.
#[derive(Debug, Clone, Default)]
pub struct NodeInfo {
    /// The node id (16 hex digits), as the node itself reported it.
    pub node_id: String,
    /// The wasm ABI version (`ABI: vN`).
    pub abi_version: u32,
    /// The raw info text (diagnostic).
    pub raw: String,
}

/// Parses `node:` and `ABI:` out of `mwctl info` text.
///
/// # Errors
///
/// [`HilError::Deploy`] when either field is absent or unparseable; the
/// whole text is attached, because at that point the text is the evidence.
pub fn parse_info(info: &str) -> Result<NodeInfo, HilError> {
    let field = |prefix: &str| {
        info.lines()
            .find_map(|l| l.strip_prefix(prefix))
            .map(str::trim)
    };
    let node_id = field("node:")
        .ok_or_else(|| HilError::Deploy(format!("no node id in info:\n{info}")))?
        .to_string();
    let abi_text =
        field("ABI:").ok_or_else(|| HilError::Deploy(format!("no ABI in info:\n{info}")))?;
    // "v10" or "v10 (mwctl expects vN)".
    let abi_version = abi_text
        .trim_start_matches('v')
        .split_whitespace()
        .next()
        .and_then(|v| v.parse().ok())
        .ok_or_else(|| HilError::Deploy(format!("unparseable ABI {abi_text:?}")))?;
    Ok(NodeInfo {
        node_id,
        abi_version,
        raw: info.to_string(),
    })
}

/// What the node holds as its binding record: the image digest it is bound
/// to and the record's version.
///
/// `mwctl info` reports no digest (`mwctl::report::format_info` prints
/// chip, firmware, node, runtime, ABI, capacity and payload status, and
/// nothing else), so the digest the **node** confirmed comes from
/// `sys/payload/binding` — `mwctl binding`, whose first two lines are
/// `image:` and `version:` (`mwctl::report::format_binding`). That digest
/// is not the same fact as the local file's: it is what the node has
/// recorded for the image it was asked to run, and the loader refuses to
/// start a payload whose bytes do not hash to it. The C6 evidence record
/// carries both and says which is which.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NodeBinding {
    /// `image:` — SHA-256 of the bound image, lowercase hex.
    pub image_sha256: String,
    /// `version:` — the binding record's version.
    pub version: u64,
}

/// Parses `mwctl binding` output.
#[must_use]
pub fn parse_binding(text: &str) -> Option<NodeBinding> {
    let field = |prefix: &str| {
        text.lines()
            .find_map(|l| l.strip_prefix(prefix))
            .map(str::trim)
    };
    let image = field("image:")?;
    let ok = image.len() == 64 && image.bytes().all(|b| b.is_ascii_hexdigit());
    Some(NodeBinding {
        image_sha256: ok.then(|| image.to_ascii_lowercase())?,
        version: field("version:")?.parse().ok()?,
    })
}

/// What the node's root of trust holds.
///
/// The fingerprint is the **attributable** operator identity in a C6
/// evidence record: it is the key the node itself pinned and verifies every
/// deploy against, unlike the mesh certificate CN, which the node never
/// sees.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NodeTrust {
    /// Whether the node has pinned a payload signing key.
    pub claimed: bool,
    /// The pinned key's fingerprint, as the node reported it.
    pub pinned_key: Option<String>,
}

/// The read-only key a `mw-posix-node` answers its own record on.
///
/// `sys/trust/info` is deliberately **not** used over the mesh: a posix
/// node does not serve it there. It is not in the gateway's default
/// allowlist, it is not one of the keys routed straight to the controller,
/// and `gw/sys` classifies everything under `sys/trust/` as `Never`, so it
/// could not be forwarded even if it were listed. What the node *does*
/// answer, and what the router ACL admits for a tool subject, is its own
/// record: id, host, claim state, pinned fingerprint
/// (`mw_gateway::provision::NodeRecord`).
pub const NODE_STATUS_KEY: &str = "sys/node/status";

/// Parses the node's own record (`sys/node/status`): `key=value` lines,
/// append-only by contract, so unknown keys are ignored.
#[must_use]
pub fn parse_node_status(text: &str) -> Option<NodeTrust> {
    let field = |name: &str| {
        text.lines()
            .find_map(|l| l.trim().strip_prefix(&format!("{name}=")))
            .map(str::trim)
    };
    // `claim=Unclaimed|Pending|Claimed`. A pending key is *not* claimed:
    // nothing is pinned until root on the node accepts it.
    let claim = field("claim")?;
    let pinned = field("pinned").filter(|p| !p.is_empty());
    Some(NodeTrust {
        claimed: claim.eq_ignore_ascii_case("claimed"),
        pinned_key: pinned.map(str::to_owned),
    })
}

/// Parses `mwctl trust info` output (`mwctl::report::format_trust`):
/// `trust: unclaimed (…)` or `trust: claimed`, and for a claimed node a
/// `pinned key:` line with the key's fingerprint and kind.
///
/// Used over a **local** link, where the key is served.
#[must_use]
pub fn parse_trust(text: &str) -> Option<NodeTrust> {
    let state = text
        .lines()
        .find_map(|l| l.strip_prefix("trust:"))
        .map(str::trim)?;
    // "unclaimed (…)", "claimed", "claimed, re-key window open (…)".
    let claimed = !state.starts_with("unclaimed");
    Some(NodeTrust {
        claimed,
        pinned_key: text
            .lines()
            .find_map(|l| l.strip_prefix("pinned key:"))
            .map(|v| v.trim().to_owned()),
    })
}

/// One transport's `mwctl`, plus whatever local diagnostic context the rig
/// can offer.
#[derive(Debug, Clone)]
pub struct Ctl {
    mwctl: PathBuf,
    link: CtlLink,
    /// A local log whose tail is attached to failures. `None` for a node
    /// this process did not start — a remote node's log is not ours to
    /// read, and pretending otherwise would put an empty section in every
    /// error.
    log: Option<PathBuf>,
}

impl Ctl {
    /// A runner for `mwctl` over `link`, attaching the tail of `log` to
    /// failures.
    #[must_use]
    pub fn new(mwctl: PathBuf, link: CtlLink, log: Option<PathBuf>) -> Self {
        Ctl { mwctl, link, log }
    }

    /// The transport.
    #[must_use]
    pub fn link(&self) -> &CtlLink {
        &self.link
    }

    /// The full argv of `args` on this transport: the link prefix, then
    /// `args`. Pinned per rung by the tests in `tests/argv.rs`.
    #[must_use]
    pub fn argv(&self, args: &[&str]) -> Vec<String> {
        let mut all = self.link.prefix();
        all.extend(args.iter().map(|a| (*a).to_string()));
        all
    }

    /// One `mwctl` invocation on this transport; stdout on success.
    ///
    /// # Errors
    ///
    /// [`HilError::Spawn`] when the binary cannot be run,
    /// [`HilError::Mwctl`] with the full output otherwise.
    pub fn run(&self, args: &[&str]) -> Result<String, HilError> {
        let argv = self.argv(args);
        let borrowed: Vec<&str> = argv.iter().map(String::as_str).collect();
        self.exec(&borrowed)
    }

    /// `mwctl` with no link prefix (`key new`, which touches no node).
    ///
    /// # Errors
    ///
    /// As [`Ctl::run`].
    pub fn run_global(&self, args: &[&str]) -> Result<String, HilError> {
        self.exec(args)
    }

    fn exec(&self, args: &[&str]) -> Result<String, HilError> {
        let out = Command::new(&self.mwctl)
            .args(args)
            .output()
            .map_err(|e| HilError::Spawn("mwctl", e.to_string()))?;
        if out.status.success() {
            Ok(String::from_utf8_lossy(&out.stdout).into_owned())
        } else {
            Err(HilError::Mwctl {
                args: args.join(" "),
                status: out.status.to_string(),
                output: format!(
                    "{}{}{}",
                    String::from_utf8_lossy(&out.stdout),
                    String::from_utf8_lossy(&out.stderr),
                    self.log_section(),
                ),
            })
        }
    }

    /// The node log tail as an error section, or nothing when there is no
    /// local log.
    fn log_section(&self) -> String {
        match self.log_tail() {
            Some(tail) => format!("\n--- node.log tail ---\n{tail}"),
            None => String::new(),
        }
    }

    /// The last lines of the local node log, when there is one.
    #[must_use]
    pub fn log_tail(&self) -> Option<String> {
        let path = self.log.as_ref()?;
        fs::read_to_string(path).ok().map(|s| {
            let lines: Vec<&str> = s.lines().rev().take(15).collect();
            lines.into_iter().rev().collect::<Vec<_>>().join("\n")
        })
    }

    /// Polls `mwctl info` until it answers.
    ///
    /// # Errors
    ///
    /// [`HilError::Deploy`] on the budget running out or `health`
    /// reporting the node gone.
    pub fn poll_info(
        &self,
        health: &mut dyn FnMut() -> Option<String>,
    ) -> Result<String, HilError> {
        self.poll(|info| Some(info.to_string()), "sys/info answer", health)
    }

    /// Polls `mwctl info` until `payload status:` equals `want`.
    ///
    /// A `trapped` payload never recovers by waiting, so it ends the wait
    /// immediately rather than at the budget.
    ///
    /// # Errors
    ///
    /// As [`Ctl::poll_info`], plus [`HilError::Deploy`] for a trap.
    pub fn poll_status(
        &self,
        want: &str,
        health: &mut dyn FnMut() -> Option<String>,
    ) -> Result<String, HilError> {
        self.poll(
            |info| {
                let status = info
                    .lines()
                    .find_map(|l| l.strip_prefix("payload status:"))
                    .map(str::trim)?;
                if status == want {
                    Some(info.to_string())
                } else if status == "trapped" {
                    Some(format!("TRAPPED\n{info}"))
                } else {
                    None
                }
            },
            "payload running",
            health,
        )
        .and_then(|info| match info.strip_prefix("TRAPPED\n") {
            Some(rest) => Err(HilError::Deploy(format!(
                "payload trapped after start:\n{rest}{}",
                self.log_section()
            ))),
            None => Ok(info),
        })
    }

    fn poll<T>(
        &self,
        accept: impl Fn(&str) -> Option<T>,
        what: &'static str,
        health: &mut dyn FnMut() -> Option<String>,
    ) -> Result<T, HilError> {
        let deadline = Instant::now() + POLL_BUDGET;
        let mut last;
        loop {
            if let Some(gone) = health() {
                return Err(HilError::Deploy(format!(
                    "the node is gone ({gone}) while waiting for {what}{}",
                    self.log_section()
                )));
            }
            match self.run(&["info"]) {
                Ok(info) => {
                    if let Some(t) = accept(&info) {
                        return Ok(t);
                    }
                    last = info;
                }
                Err(e) => last = e.to_string(),
            }
            if Instant::now() >= deadline {
                return Err(HilError::Deploy(format!(
                    "timed out waiting for {what}; last:\n{last}{}",
                    self.log_section()
                )));
            }
            std::thread::sleep(POLL_PAUSE);
        }
    }
}

/// One deploy's inputs.
#[derive(Debug, Clone)]
pub struct DeployPlan<'a> {
    /// A per-set `aluda build` output directory (`payload.wasm` +
    /// `binding.bin` + `manifest.json`).
    pub image_dir: &'a Path,
    /// The channel→key map to bind (see [`crate::binding`]).
    pub binding: &'a Binding,
    /// The payload signing key `mwctl` signs the bind, the commit and the
    /// start with.
    pub key: &'a Path,
    /// The version signed into `sys/payload/bind`.
    pub binding_version: u64,
    /// The version signed into the upload's commit.
    pub upload_version: u64,
    /// Run `trust claim` over this transport first.
    ///
    /// C5: yes — the PTY is physical presence enough for a bench rig. C6:
    /// **no**. `mwctl` refuses `trust claim` over Zenoh client-side and the
    /// router ACL denies `@mw/node/*/sys/trust/claim` independently, so
    /// claiming is out of band by design (`docs/fleet-rung.md` §4). A C6
    /// deploy checks the node is already claimed and names the
    /// propose/accept remedy if it is not; it never tries to claim over
    /// the mesh.
    pub claim: bool,
}

/// The deploy verb sequence, shared by both rungs (module docs).
///
/// Returns the parsed `mwctl info` of the node once its payload is
/// running.
///
/// # Errors
///
/// Any [`HilError`]; a failing step carries its captured output and, when
/// the rig has a local node log, its tail.
pub fn run_deploy(
    ctl: &Ctl,
    plan: &DeployPlan<'_>,
    health: &mut dyn FnMut() -> Option<String>,
) -> Result<NodeInfo, HilError> {
    let key = path_str(plan.key);

    // The node answers `sys/info` once its device thread serves the link;
    // on C5 the gateway and Zenoh session come up first, on C6 the node has
    // to reach the router and declare its queryables.
    ctl.poll_info(health)?;

    if plan.claim {
        ctl.run(&["trust", "claim", "--key", &key])?;
    }

    // Bind the three channels; the record applies at the payload's next
    // start.
    let wasm = plan.image_dir.join("payload.wasm");
    let wasm_s = path_str(&wasm);
    let bind_version = plan.binding_version.to_string();
    let mut bind_args = vec!["bind", wasm_s.as_str()];
    let specs = plan.binding.specs();
    for s in &specs {
        bind_args.push(s);
    }
    bind_args.extend_from_slice(&["--key", &key, "--version", &bind_version]);
    ctl.run(&bind_args)?;

    let upload_version = plan.upload_version.to_string();
    ctl.run(&[
        "upload",
        &wasm_s,
        "--key",
        &key,
        "--version",
        &upload_version,
        "--start",
    ])?;

    let info = ctl.poll_status("running", health)?;
    parse_info(&info)
}

/// A path as `mwctl` takes it on the command line.
#[must_use]
pub fn path_str(p: &Path) -> String {
    p.display().to_string()
}
