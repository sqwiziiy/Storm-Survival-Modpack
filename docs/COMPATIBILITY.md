# Compatibility

The pack includes four Storm Survival compatibility components for the pinned Minecraft 1.20.1 setup. Each has a narrow scope; support for other game or mod versions is not implied.

## Crop Farmland Compat

[Crop Farmland Compat](https://modrinth.com/mod/storm-survival-crop-farmland-compat) `0.2.0+mc1.20.1` (project `JqhAOdLy`, version `WKCusTEU`) extends selected Farm & Charm and HerbalBrews crop checks to Regions Unexplored peat and silt soils. The implementation is limited to the crop and soil integrations documented by the project. It does not change all crop placement rules.

Related projects: [Farm & Charm](https://modrinth.com/mod/lets-do-farm-charm), [HerbalBrews](https://modrinth.com/mod/lets-do-herbalbrews), and [Regions Unexplored](https://modrinth.com/mod/regions-unexplored).

## Backpack Slot Death Drop

[Backpack Slot Death Drop](https://modrinth.com/mod/storm-survival-backpack-slot-death-drop) `0.1.6+mc1.20.1` (project `1FmkgXRu`, version `ZvQJmKDk`) handles a Traveler’s Backpack equipped in Trinkets `chest/back` during the player death/drop flow, so it can be recovered with the pack’s corpse and revival mechanics. Its target is that equipped backpack slot; it does not change general inventory, keep-inventory, or other accessory behavior.

Related projects: [Traveler’s Backpack](https://modrinth.com/mod/travelersbackpack), [Trinkets](https://modrinth.com/mod/trinkets), [Player Corpse](https://modrinth.com/mod/player-corpse), and [Hardcore Revival](https://modrinth.com/mod/hardcore-revival).

## Farmland Compat datapack

[Farmland Compat](https://modrinth.com/mod/storm-survival-farmland-compat) `0.1.0+mc1.20.1` (project `ksEAnWJX`, version `G6s5U4ai`) adds Regions Unexplored peat and silt to Farm & Charm’s farmland block tag. Crops that use that shared tag, including Brewery hops, can recognize those soils. A crop with its own soil check may behave differently.

Related projects: [Farm & Charm](https://modrinth.com/mod/lets-do-farm-charm), [Regions Unexplored](https://modrinth.com/mod/regions-unexplored), and [Brewery](https://modrinth.com/mod/lets-do-brewery-farmcharm-compat).

## Runtime Compat datapack

[Runtime Compat](https://modrinth.com/mod/storm-survival-runtime-compat) `0.1.0+mc1.20.1` (project `zZPiL6P1`, version `BSWlpyFl`) redirects two Corn Expansion Create milling recipe IDs to Farm & Charm mincer recipes and supplies narrow Horde Nights function/advancement compatibility for absent optional Creeper Overhaul integrations. It does not add Create or Creeper Overhaul.

Related projects: [Corn Expansion](https://modrinth.com/mod/lets-do-addon-corn-expansion) and [Horde Nights](https://modrinth.com/mod/blood-moon).

## Delivery and licenses

Paxi loads the two included global datapack ZIPs from `config/paxi/datapacks/` for new worlds. Existing worlds may need their datapack state checked in-game. The Farmland and Runtime ZIPs are each included once. Their licenses remain independent: Crop Farmland Compat, Backpack Slot Death Drop, and Farmland Compat are MIT; Runtime Compat is GPL-3.0-or-later and retains its included license and attribution notice. See [third-party notices](THIRD_PARTY_NOTICES.md).

[BACAP](https://modrinth.com/datapack/blazeandcave-advancements-pack) is optional manual content and is not included.
