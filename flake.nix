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

      # Runtime dependencies, mirroring [project].dependencies in pyproject.toml.
      runtimeDeps = ps: [
        ps.pydantic
        ps.toml
        ps.tomli
        ps.jinja2
        ps.fastapi
        ps.uvicorn
      ];

      # Extra packages needed to run the test suite and linters.
      devDeps = ps: [
        ps.pytest
        ps.pytest-cov
        ps.httpx # fastapi TestClient
      ];

      # Pinned rather than tracking pkgs.python3 (currently 3.14), to stay near
      # the 3.9-3.11 matrix this project's CI tests. python311 itself cannot be
      # used: fastapi -> starlette -> sphinx is not built for 3.11 in nixpkgs.
      pythonFor = pkgs: pkgs.python312;

      # The C++ toolchain the generated code (and tests/test_codegen.py) needs.
      cxxTools = pkgs: [
        pkgs.cmake
        pkgs.ninja
        pkgs.gnumake
        pkgs.git # generated CMakeLists fetches googletest via FetchContent
      ];
    in
    {
      packages = forAllSystems (
        pkgs:
        let
          python = pythonFor pkgs;
          pyEnv = python.withPackages runtimeDeps;
        in
        rec {
          default = aluda;

          # src/main.py and src/aluda/__main__.py bootstrap their own sys.path
          # relative to the repo layout, so the tree is installed as-is and
          # driven through a wrapper rather than repackaged as a wheel.
          aluda = pkgs.stdenv.mkDerivation {
            pname = "aluda";
            version = "0.1.0";
            src = ./.;

            nativeBuildInputs = [ pkgs.makeWrapper ];
            dontConfigure = true;
            dontBuild = true;

            installPhase = ''
              runHook preInstall

              mkdir -p $out/libexec/aluda $out/bin
              cp -r src $out/libexec/aluda/src
              install -Dm644 aluda_system_model.toml $out/libexec/aluda/aluda_system_model.toml

              makeWrapper ${pyEnv}/bin/python $out/bin/aluda \
                --add-flags "$out/libexec/aluda/src/main.py" \
                --prefix PYTHONPATH : "$out/libexec/aluda:$out/libexec/aluda/src" \
                --prefix PATH : "${pkgs.lib.makeBinPath (cxxTools pkgs)}"

              runHook postInstall
            '';

            meta = {
              description = "Model-based development environment for robot software";
              homepage = "https://github.com/jvishnefske/aludaModelBasedDevelopment";
              license = pkgs.lib.licenses.mit;
              mainProgram = "aluda";
              platforms = systems;
            };
          };
        }
      );

      apps = forAllSystems (pkgs: rec {
        default = aluda;
        aluda = {
          type = "app";
          program = "${self.packages.${pkgs.system}.aluda}/bin/aluda";
        };
      });

      devShells = forAllSystems (
        pkgs:
        let
          python = pythonFor pkgs;
        in
        {
          default = pkgs.mkShell {
            packages =
              [
                (rustToolchain pkgs)
                pkgs.trunk # aluda-app wasm build
                pkgs.wasm-bindgen-cli
                pkgs.pkg-config
                (python.withPackages (ps: runtimeDeps ps ++ devDeps ps))
                pkgs.ruff
              ]
              ++ guiDeps pkgs
              ++ cxxTools pkgs;

            # winit/glow dlopen these at run time on Linux.
            LD_LIBRARY_PATH = nixpkgs.lib.makeLibraryPath (guiDeps pkgs);

            shellHook = ''
              echo "aluda dev shell - rust $(rustc --version | cut -d' ' -f2), python ${python.version}"
              echo "  make test | make lint | make coverage | cargo test --workspace"
            '';
          };
        }
      );

      checks = forAllSystems (
        pkgs:
        let
          python = pythonFor pkgs;
          pyTestEnv = python.withPackages (ps: runtimeDeps ps ++ devDeps ps);
        in
        {
          inherit (self.packages.${pkgs.system}) aluda;

          # tests/test_codegen.py is excluded: the CMakeLists it generates pulls
          # googletest over the network via FetchContent, which the build sandbox
          # has no access to. Run it in the dev shell with `make test`.
          pytest =
            pkgs.runCommand "aluda-pytest"
              {
                nativeBuildInputs = [ pyTestEnv ];
              }
              ''
                cp -r ${./.} src-tree
                chmod -R u+w src-tree
                cd src-tree
                pytest tests -v --ignore=tests/test_codegen.py
                touch $out
              '';

          lint =
            pkgs.runCommand "aluda-lint"
              {
                nativeBuildInputs = [ pkgs.ruff ];
              }
              ''
                cd ${./.}
                ruff check --no-cache src tests thermostat_logic.py rk45_solver_logic.py
                touch $out
              '';
        }
      );

      formatter = forAllSystems (pkgs: pkgs.nixfmt-rfc-style);
    };
}
