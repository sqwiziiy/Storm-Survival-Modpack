# Changelog

## Unreleased

Storm Survival is currently being assembled for its first `1.0.0` release.

### Added
- Initial packwiz source bootstrap from the authoritative Prism Launcher instance.
- Exact Modrinth-backed metadata for the subset of installed mods matched during the initial audit.
- Paxi `1.20-Fabric-4.0` and the MIT Farmland Compat datapack as a global `config/paxi/datapacks/` override.
- A project-owned runtime compatibility datapack for absent optional Horde Nights integrations and Corn Expansion's Create-only recipe IDs.
- Phase 9 companion registry, ecosystem link map, backpack death-drop architecture/manual matrix, and publication/legal audit reports.

### Changed
- Farmland Compat delivery is now prepared for global world loading through Paxi; runtime verification remains pending.
- Chat Patches is the sole installed chat-history/chat-UI patch; the conflicting More Chat History entry was removed.

### Fixed
- Removed the Chat Patches/More Chat History mod conflict from the pack definition.
- Confirmed the installed Farmland Compat archive is the exact project-owned ZIP; crop planting investigation remains open for runtime validation.
- Removed two reproducible pre-1.0 runtime parser failures without adding Create or Creeper Overhaul.
