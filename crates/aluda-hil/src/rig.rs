//! Rig orchestration: the scratch run directory, the `socat` PTY pair,
//! the in-process Zenoh listener the node needs, the `mw-posix-node`
//! process, and the `mwctl` deploy steps (key, claim, bind, upload,
//! start), with robust `mwctl info` polling and kill-on-drop cleanup.
//!
//! One rig owns one run directory with its own PTY pair, so concurrent
//! rigs never share paths. Drop order (field order below): the node is
//! killed first, then `socat`, then the Zenoh session; the run directory
//! is removed last unless `keep` was set.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use middleware::zenoh::{SessionConfig, ZenohTransport};

use crate::HilError;

/// Fixed node id for rig nodes (any 16 hex digits; rigs never share a
/// Zenoh network, so collisions cannot happen).
pub const NODE_ID: &str = "a1da000000000001";

/// How long deploy steps may poll before giving up.
const POLL_BUDGET: Duration = Duration::from_secs(30);

/// A child process killed (and reaped) on drop.
struct ChildGuard {
    child: Child,
}

impl ChildGuard {
    fn spawn(name: &'static str, cmd: &mut Command) -> Result<Self, HilError> {
        let child = cmd
            .spawn()
            .map_err(|e| HilError::Spawn(name, e.to_string()))?;
        Ok(ChildGuard { child })
    }

    /// Whether the child already exited (its status text, if so).
    fn exited(&mut self) -> Option<String> {
        match self.child.try_wait() {
            Ok(Some(status)) => Some(status.to_string()),
            Ok(None) => None,
            Err(e) => Some(format!("try_wait: {e}")),
        }
    }
}

impl Drop for ChildGuard {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// The in-process Zenoh listener the node's session connects to
/// (`mw-posix-node` refuses to start without a reachable
/// `MW_ZENOH_ROUTER`). The session must outlive the node process.
struct ZenohListener {
    _session: ZenohTransport,
    _rt: tokio::runtime::Runtime,
    endpoint: String,
}

impl ZenohListener {
    fn open() -> Result<Self, HilError> {
        // Reserve a loopback port by binding port 0 (never probed), as
        // posix-node's own end-to-end test does.
        let port = std::net::TcpListener::bind("127.0.0.1:0")
            .and_then(|l| l.local_addr())
            .map_err(|e| HilError::Zenoh(format!("reserve port: {e}")))?
            .port();
        let endpoint = format!("tcp/127.0.0.1:{port}");
        let rt = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(1)
            .enable_all()
            .build()
            .map_err(|e| HilError::Zenoh(format!("tokio: {e}")))?;
        let config = SessionConfig::new()
            .listen(endpoint.clone())
            .build()
            .map_err(|e| HilError::Zenoh(format!("config: {e}")))?;
        let session = rt
            .block_on(ZenohTransport::open(config))
            .map_err(|e| HilError::Zenoh(format!("open: {e}")))?;
        Ok(ZenohListener {
            _session: session,
            _rt: rt,
            endpoint,
        })
    }
}

/// Where the middleware checkout and its two binaries live.
#[derive(Debug, Clone)]
pub struct MiddlewareTools {
    /// The middleware repository root (`../middleware` by default).
    pub repo: PathBuf,
    /// `mw-posix-node` binary.
    pub node: PathBuf,
    /// `mwctl` binary.
    pub mwctl: PathBuf,
}

impl MiddlewareTools {
    /// Resolves the middleware checkout next to this workspace
    /// (`ALUDA_HIL_MIDDLEWARE` overrides) and its debug binaries
    /// (`ALUDA_HIL_NODE_BIN` / `ALUDA_HIL_MWCTL_BIN` override).
    ///
    /// # Errors
    ///
    /// [`HilError::MissingTool`] when the repository does not exist.
    pub fn resolve() -> Result<Self, HilError> {
        let repo = match std::env::var_os("ALUDA_HIL_MIDDLEWARE") {
            Some(d) if !d.is_empty() => PathBuf::from(d),
            _ => Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../middleware"),
        };
        let repo = repo.canonicalize().unwrap_or(repo);
        if !repo.is_dir() {
            return Err(HilError::MissingTool(repo, "middleware checkout".into()));
        }
        let bin = |env: &str, name: &str| match std::env::var_os(env) {
            Some(p) if !p.is_empty() => PathBuf::from(p),
            _ => repo.join("target/debug").join(name),
        };
        Ok(MiddlewareTools {
            node: bin("ALUDA_HIL_NODE_BIN", "mw-posix-node"),
            mwctl: bin("ALUDA_HIL_MWCTL_BIN", "mwctl"),
            repo,
        })
    }

    /// Builds the missing binaries with `cargo build -p mw-posix-node -p
    /// mwctl` from the middleware repo root. The first build compiles the
    /// whole middleware tree (several minutes); later calls are no-ops.
    ///
    /// Cargo is taken from `$CARGO` (cargo sets it for the processes it
    /// spawns, so the test runner's own cargo is reused) and falls back to
    /// `cargo` on `PATH`. It is deliberately *not* `nix develop -c cargo`:
    /// the dev shell is how cargo gets onto `PATH` here in the first place,
    /// so by the time a test runs it is already there, and CI runners have
    /// no `nix` at all. Middleware's own CI builds these two binaries with
    /// plain cargo on `ubuntu-latest`, so no dev shell is needed for them.
    ///
    /// The test run's own build environment is scrubbed first, the same way
    /// `aluda_codegen_wasm` scrubs it for the payload build. These two are
    /// tools the rig *runs*, not code under test: under `cargo llvm-cov`
    /// the inherited `RUSTFLAGS` would build them with `-C
    /// instrument-coverage`, which both slows the node enough to threaten
    /// the §7.5 C5 latency tolerances and merges its counters into this
    /// repo's coverage report.
    ///
    /// # Errors
    ///
    /// [`HilError::Build`] when the build fails.
    pub fn ensure_built(&self) -> Result<(), HilError> {
        if self.node.is_file() && self.mwctl.is_file() {
            return Ok(());
        }
        let cargo = std::env::var_os("CARGO").unwrap_or_else(|| "cargo".into());
        let out = Command::new(&cargo)
            .args(["build", "-p", "mw-posix-node", "-p", "mwctl"])
            .current_dir(&self.repo)
            .env_remove("RUSTFLAGS")
            .env_remove("CARGO_ENCODED_RUSTFLAGS")
            .env_remove("CARGO_BUILD_TARGET")
            .env_remove("RUSTC_WORKSPACE_WRAPPER")
            .env_remove("RUSTC_WRAPPER")
            .env_remove("LLVM_PROFILE_FILE")
            .output()
            .map_err(|e| HilError::Build(format!("{}: {e}", Path::new(&cargo).display())))?;
        if !out.status.success() {
            return Err(HilError::Build(format!(
                "middleware build failed ({}):\n{}",
                out.status,
                String::from_utf8_lossy(&out.stderr)
            )));
        }
        if self.node.is_file() && self.mwctl.is_file() {
            Ok(())
        } else {
            Err(HilError::Build(
                "build succeeded but binaries missing".into(),
            ))
        }
    }

    /// `git describe --always --dirty --tags` of the checkout (provenance
    /// for the evidence record); `"unknown"` when git fails.
    #[must_use]
    pub fn describe(&self) -> String {
        self.git(&["describe", "--always", "--dirty", "--tags"])
    }

    /// The checkout's exact `HEAD` commit; `"unknown"` when git fails.
    #[must_use]
    pub fn commit(&self) -> String {
        self.git(&["rev-parse", "HEAD"])
    }

    fn git(&self, args: &[&str]) -> String {
        Command::new("git")
            .args(args)
            .current_dir(&self.repo)
            .output()
            .ok()
            .filter(|o| o.status.success())
            .map_or_else(
                || "unknown".to_string(),
                |o| String::from_utf8_lossy(&o.stdout).trim().to_string(),
            )
    }
}

/// What `mwctl info` reported once the payload was running.
#[derive(Debug, Clone, Default)]
pub struct NodeInfo {
    /// The node id (16 hex digits).
    pub node_id: String,
    /// The wasm ABI version (`ABI: vN`).
    pub abi_version: u32,
    /// The raw info text (diagnostic).
    pub raw: String,
}

/// A deployed rig: node running the uploaded payload, host PTY free for
/// the plant link.
pub struct Rig {
    /// The scratch run directory (PTYs, state, key, logs).
    pub run_dir: PathBuf,
    /// The host end of the PTY pair (open with
    /// [`crate::serial::PlantLink::open`] after deploy).
    pub host_pty: PathBuf,
    /// `mwctl info` facts after the payload started.
    pub info: NodeInfo,
    /// The binding version signed into `sys/payload/bind`.
    pub binding_version: u64,
    /// The signed upload version.
    pub upload_version: u64,
    /// Tool paths and provenance.
    pub tools: MiddlewareTools,
    /// Keep the run directory on drop (diagnostics).
    pub keep: bool,
    node: ChildGuard,
    socat: ChildGuard,
    _zenoh: ZenohListener,
}

impl Drop for Rig {
    fn drop(&mut self) {
        let _ = self.node.child.kill();
        let _ = self.node.child.wait();
        let _ = self.socat.child.kill();
        let _ = self.socat.child.wait();
        if !self.keep {
            let _ = fs::remove_dir_all(&self.run_dir);
        }
    }
}

fn unix_time() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(1)
}

impl Rig {
    /// Brings the whole rig up and deploys `image_dir` (a per-set
    /// `aluda build` output directory: `payload.wasm` + `binding.bin` +
    /// `manifest.json`):
    ///
    /// scratch run dir → in-process Zenoh listener → `socat` PTY pair →
    /// `mw-posix-node` on the node PTY with a fresh state dir → `mwctl
    /// key new` (dev seed in the run dir) → poll `mwctl info` → `trust
    /// claim` → `bind` (same channel→key map as the committed
    /// `binding.bin`) → `upload --key --start` → poll `info` until
    /// `payload status: running`.
    ///
    /// # Errors
    ///
    /// Any [`HilError`]; failures carry the step's captured output and
    /// the node log tail.
    pub fn deploy(image_dir: &Path, keep: bool) -> Result<Self, HilError> {
        let tools = MiddlewareTools::resolve()?;
        tools.ensure_built()?;

        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0);
        let run_dir =
            std::env::temp_dir().join(format!("aluda-hil-{}-{nanos:09}", std::process::id()));
        fs::create_dir_all(run_dir.join("state")).map_err(|e| HilError::Io(run_dir.clone(), e))?;

        let zenoh = ZenohListener::open()?;

        let node_pty = run_dir.join("node.pty");
        let host_pty = run_dir.join("host.pty");
        let pty_arg = |p: &Path| format!("pty,raw,echo=0,link={}", p.display());
        let socat = ChildGuard::spawn(
            "socat",
            Command::new("socat")
                .arg(pty_arg(&node_pty))
                .arg(pty_arg(&host_pty))
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null()),
        )?;
        wait_for(
            || node_pty.exists() && host_pty.exists(),
            Duration::from_secs(10),
            "socat PTY pair",
        )?;

        let node_log = fs::File::create(run_dir.join("node.log"))
            .map_err(|e| HilError::Io(run_dir.clone(), e))?;
        let node_log_err = node_log
            .try_clone()
            .map_err(|e| HilError::Io(run_dir.clone(), e))?;
        let mut node_cmd = Command::new(&tools.node);
        node_cmd
            .env_clear()
            .env("PATH", std::env::var_os("PATH").unwrap_or_default())
            .env("MW_POSIX_NODE_STATE", run_dir.join("state"))
            .env("MW_POSIX_NODE_NODE_ID", NODE_ID)
            .env("MW_POSIX_NODE_LOCAL_SERIAL", &node_pty)
            .env("MW_ZENOH_ROUTER", &zenoh.endpoint)
            .stdin(Stdio::null())
            .stdout(Stdio::from(node_log))
            .stderr(Stdio::from(node_log_err));
        let node = ChildGuard::spawn("mw-posix-node", &mut node_cmd)?;

        let mut rig = Rig {
            host_pty,
            info: NodeInfo::default(),
            binding_version: unix_time(),
            upload_version: unix_time(),
            tools,
            keep,
            node,
            socat,
            _zenoh: zenoh,
            run_dir,
        };

        let key = rig.run_dir.join("dev.key");
        rig.mwctl_global(&["key", "new", &path_str(&key)])?;

        // The node answers `sys/info` once its device thread serves the
        // local link; the gateway and Zenoh session come up first.
        rig.poll_info()?;
        let key_s = path_str(&key);
        rig.mwctl(&["trust", "claim", "--key", &key_s])?;

        // Bind the three channels exactly as the committed `binding.bin`
        // maps them; the record applies at the payload's next start.
        let wasm = image_dir.join("payload.wasm");
        let wasm_s = path_str(&wasm);
        let bind_version = rig.binding_version.to_string();
        let mut bind_args = vec!["bind", wasm_s.as_str()];
        let specs: Vec<String> = aluda_lower::payload_gen::CHANNEL_KEYS
            .iter()
            .map(|(channel, key)| format!("{channel}=key:{key}"))
            .collect();
        for s in &specs {
            bind_args.push(s);
        }
        bind_args.extend_from_slice(&["--key", &key_s, "--version", &bind_version]);
        rig.mwctl(&bind_args)?;

        let upload_version = rig.upload_version.to_string();
        rig.mwctl(&[
            "upload",
            &wasm_s,
            "--key",
            &key_s,
            "--version",
            &upload_version,
            "--start",
        ])?;

        let info = rig.poll_status("running")?;
        rig.info = parse_info(&info)?;
        Ok(rig)
    }

    /// One `mwctl` invocation against the host PTY; stdout on success,
    /// the full output in the error otherwise.
    fn mwctl(&mut self, args: &[&str]) -> Result<String, HilError> {
        let port = path_str(&self.host_pty);
        let mut all = vec!["--port", port.as_str(), "--timeout", "2000"];
        all.extend_from_slice(args);
        self.mwctl_run(&all)
    }

    /// `mwctl` without a port (`key new`).
    fn mwctl_global(&mut self, args: &[&str]) -> Result<String, HilError> {
        self.mwctl_run(args)
    }

    fn mwctl_run(&mut self, args: &[&str]) -> Result<String, HilError> {
        let out = Command::new(&self.tools.mwctl)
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
                    "{}{}\n--- node.log tail ---\n{}",
                    String::from_utf8_lossy(&out.stdout),
                    String::from_utf8_lossy(&out.stderr),
                    self.node_log_tail(),
                ),
            })
        }
    }

    /// Polls `mwctl info` until it answers (device thread up).
    fn poll_info(&mut self) -> Result<String, HilError> {
        self.poll(|info| Some(info.to_string()), "sys/info answer")
    }

    /// Polls `mwctl info` until `payload status:` equals `want`.
    fn poll_status(&mut self, want: &str) -> Result<String, HilError> {
        self.poll(
            |info| {
                let status = info
                    .lines()
                    .find_map(|l| l.strip_prefix("payload status:"))
                    .map(str::trim)?;
                if status == want {
                    Some(info.to_string())
                } else if status == "trapped" {
                    // A trapped payload never recovers by waiting.
                    Some(format!("TRAPPED\n{info}"))
                } else {
                    None
                }
            },
            "payload running",
        )
        .and_then(|info| {
            if let Some(rest) = info.strip_prefix("TRAPPED\n") {
                Err(HilError::Deploy(format!(
                    "payload trapped after start:\n{rest}\n--- node.log tail ---\n{}",
                    self.node_log_tail()
                )))
            } else {
                Ok(info)
            }
        })
    }

    fn poll<T>(
        &mut self,
        accept: impl Fn(&str) -> Option<T>,
        what: &'static str,
    ) -> Result<T, HilError> {
        let deadline = Instant::now() + POLL_BUDGET;
        let mut last;
        loop {
            if let Some(exit) = self.node.exited() {
                return Err(HilError::Deploy(format!(
                    "mw-posix-node exited ({exit}) while waiting for {what}\n--- node.log tail ---\n{}",
                    self.node_log_tail()
                )));
            }
            match self.mwctl(&["info"]) {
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
                    "timed out waiting for {what}; last:\n{last}\n--- node.log tail ---\n{}",
                    self.node_log_tail()
                )));
            }
            std::thread::sleep(Duration::from_millis(200));
        }
    }

    /// The last lines of the node's log (for error context).
    fn node_log_tail(&self) -> String {
        fs::read_to_string(self.run_dir.join("node.log"))
            .map(|s| {
                let lines: Vec<&str> = s.lines().rev().take(15).collect();
                lines.into_iter().rev().collect::<Vec<_>>().join("\n")
            })
            .unwrap_or_default()
    }
}

fn path_str(p: &Path) -> String {
    p.display().to_string()
}

/// Parses `node:` and `ABI:` out of `mwctl info` text.
fn parse_info(info: &str) -> Result<NodeInfo, HilError> {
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

/// Waits (polling) until `ready` or the timeout.
fn wait_for(
    ready: impl Fn() -> bool,
    timeout: Duration,
    what: &'static str,
) -> Result<(), HilError> {
    let deadline = Instant::now() + timeout;
    while !ready() {
        if Instant::now() >= deadline {
            return Err(HilError::Deploy(format!("timed out waiting for {what}")));
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    Ok(())
}
