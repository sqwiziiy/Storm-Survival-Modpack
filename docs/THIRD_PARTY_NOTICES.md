# Third-party notices

Original Storm Survival documentation and Packwiz manifest/index metadata authored for this project are licensed under MPL-2.0 where the project holds the necessary rights. The scope is identified in [`MPL-2.0-NOTICE.txt`](MPL-2.0-NOTICE.txt); the complete license is in [`LICENSE`](../LICENSE). The generated `modrinth.index.json` is the executable form of the Packwiz metadata and is covered by the same scope. The matching Exhibit A notice is shipped in the `.mrpack` under `overrides/licenses/MPL-2.0-NOTICE.txt`. A published release must link to the version-matched Packwiz source form. The notice does not cover upstream-generated configuration defaults, third-party works, or independently licensed compatibility projects.

## Modrinth dependencies and visual assets

The manifest points to 122 Modrinth-hosted mod files, one resource-pack file, and three shader files. Those downloads retain their respective project terms. A project page or Modrinth-hosted file does not grant rights to mirror a different file or redistribute outside the applicable platform rules. The exact pinned projects and versions are listed in [MODLIST.md](MODLIST.md).

The pinned visual assets have separate terms: [Default Dark Mode](https://modrinth.com/resourcepack/default-dark-mode) identifies `CC-BY-NC-SA-4.0`; [MakeUp - Ultra Fast](https://modrinth.com/shader/makeup-ultra-fast-shaders) identifies `LGPL-3.0-or-later`; [Complementary Shaders - Reimagined](https://modrinth.com/shader/complementary-reimagined) refers to a custom license; [Photon Shaders](https://modrinth.com/shader/photon-shader) has no standard license identified in its project metadata. Check each project's current terms before distributing those files outside the Modrinth-hosted modpack flow. The resource pack is installed but disabled by default; shader packs are installed as optional client assets and are not claimed to be enabled.

## Storm Survival compatibility projects

- [Crop Farmland Compat](https://modrinth.com/mod/storm-survival-crop-farmland-compat) `0.2.0+mc1.20.1`: MIT; see the [pinned source license](https://github.com/sqwiziiy/storm-survival-crop-farmland-compat/blob/v0.2.0%2Bmc1.20.1/LICENSE).
- [Backpack Slot Death Drop](https://modrinth.com/mod/storm-survival-backpack-slot-death-drop) `0.1.6+mc1.20.1`: MIT; see the [pinned source license](https://github.com/sqwiziiy/Storm-Survival-Backpack-Slot-Death-Drop/blob/v0.1.6%2Bmc1.20.1/LICENSE).
- [Farmland Compat](https://modrinth.com/mod/storm-survival-farmland-compat) `0.1.0+mc1.20.1`: MIT; the [pinned source license](https://github.com/sqwiziiy/storm-survival-farmland-compat/blob/v0.1.0%2Bmc1.20.1/LICENSE) states `Copyright (c) 2026 sqwiziiy`. The embedded ZIP does not contain this notice; the `.mrpack` carries the exact MIT license text separately at `overrides/licenses/FARMLAND-COMPAT-MIT.txt`.
- [Runtime Compat](https://modrinth.com/mod/storm-survival-runtime-compat) `0.1.0+mc1.20.1`: GPL-3.0-or-later; its [pinned source](https://github.com/sqwiziiy/Storm-Survival-Runtime-Compat/tree/v0.1.0%2Bmc1.20.1) and embedded ZIP retain `LICENSE` and `NOTICE.txt`.

These separate projects keep their own licenses and copyright notices. The root MPL-2.0 license does not replace them.

Runtime Compat includes two recipe definitions based on the equivalent Farm & Charm mincer recipes from [Corn Expansion](https://github.com/Ninjdai/CornExpansion). Its included `NOTICE.txt` identifies Corn Expansion and the source of those recipes. No other Corn Expansion files are included.

The project alias `sqwiziiy` is used for project attribution where appropriate. It does not assert ownership of third-party material.
