{
  description = "Aluda - model-based development environment for robot software";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    # Prebuilt upstream Rust toolchains; same pin style as ../middleware so
    # the 1.95.0 toolchain already in the local store is reused.
    rust-overlay = {
      url = "github:oxalica/rust-overlay";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    { self, nixpkgs, rust-overlay }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "x86_64-darwin"
        "aarch64-darwin"
      ];

      forAllSystems =
        f:
        nixpkgs.lib.genAttrs systems (
          system:
          f (
            import nixpkgs {
              inherit system;
              overlays = [ rust-overlay.overlays.default ];
            }
          )
        );

      # Pinned to match ../middleware (nix/rust.nix); wasm32 for payloads,
      # the sim kernel and the egui app (trunk build).
      rustToolchain =
        pkgs:
        pkgs.rust-bin.stable."1.95.0".default.override {
          targets = [ "wasm32-unknown-unknown" ];
          # llvm-profdata/llvm-cov, which cargo-llvm-cov drives.
          extensions = [ "llvm-tools-preview" ];
        };

      # Native link-time dependencies of eframe/winit on Linux (aluda-app).
      guiDeps =
        pkgs:
        nixpkgs.lib.optionals pkgs.stdenv.isLinux [
          pkgs.libxkbcommon
          pkgs.wayland
          pkgs.libGL
          pkgs.xorg.libX11
          pkgs.xorg.libXcursor
          pkgs.xorg.libXi
          pkgs.xorg.libXrandr
        ];
    in
    {
      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (rustToolchain pkgs)
            pkgs.trunk # aluda-app wasm build
            pkgs.wasm-bindgen-cli
            pkgs.pkg-config
            pkgs.cargo-llvm-cov # make coverage
            pkgs.socat # the aluda-hil rig's PTY pair
          ]
          ++ guiDeps pkgs;

          # winit/glow dlopen these at run time on Linux.
          LD_LIBRARY_PATH = nixpkgs.lib.makeLibraryPath (guiDeps pkgs);

          shellHook = ''
            echo "aluda dev shell - rust $(rustc --version | cut -d' ' -f2)"
            echo "  make test | make lint | make coverage | cargo test --workspace"
          '';
        };
      });

      formatter = forAllSystems (pkgs: pkgs.nixfmt-rfc-style);
    };
}
