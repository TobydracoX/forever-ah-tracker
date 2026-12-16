import re
HERBS={"Peacebloom","Silverleaf","Earthroot","Mageroyal","Briarthorn","Stranglekelp","Bruiseweed","Wild Steelbloom","Grave Moss","Kingsblood","Liferoot","Fadeleaf","Goldthorn","Khadgar's Whisker","Wintersbite","Firebloom","Purple Lotus","Arthas' Tears","Sungrass","Blindweed","Ghost Mushroom","Gromsblood","Golden Sansam","Dreamfoil","Mountain Silversage","Plaguebloom","Icecap","Black Lotus","Death Lotus","Wildvine","Swiftthistle","Bloodthistle","Rosecap","Demonsage","Marefoil","Stranglevine"}
def group(name,k,c):
  n=name
  if n in HERBS: return "Herbs"
  if re.search(r"\b(Bar|Ore)\b",n) or n in("Arcane Crystal","Fel Crystal","Dense Stone","Solid Stone","Heavy Stone","Dense Blasting Powder"): return "Ores, bars & stone"
  if re.search(r"(Cloth|Bolt of|Felcloth|Mooncloth|Runecloth|Silk|Spider's Silk|Thread)",n): return "Cloth"
  if re.search(r"(Leather|Hide|Scale|Dragonscale|Carapace)",n) and "Potion" not in n: return "Leather & scales"
  if re.search(r"(Dye)",n): return "Other"
  if re.search(r"(Dust|Eternal Essence|Nether Essence|Mystic Essence|Astral Essence|Magic Essence|Shard|Nexus Crystal)",n): return "Enchanting mats"
  if re.search(r"(Elemental|Essence of|Heart of Fire|Core of Earth|Globe of Water|Breath of Wind|Ichor|Living Essence|Righteous Orb)",n): return "Elemental"
  if re.search(r"(Flask|Potion|Elixir|Draught|Oil$|Elixir)",n) or k=="Potion / elixir": return "Potions, elixirs & flasks"
  if k=="Food / drink" or re.search(r"(Steak|Stew|Fish|Salmon|Biscuit|Tea|Smoothie|Jam|Bread|Chili|Omelet|Raptor|Bisque|Bruscitti|Sliders|Poivre|Water|Juice|Dew)",n): return "Food & drink"
  if re.search(r"(Pearl|Sapphire|Ruby|Emerald|Opal|Diamond|Citrine|Moonstone|Jade|Agate|Shadowgem|Tigerseye|Azerothian|Topaz|Malachite|Garnet|Bloodstone)",n): return "Gems & pearls"
  if re.search(r"(Bomb|Grenade|Dynamite|Charge|Sheep|Mine|Repair|Powder|Tube|Widget|Kit|Bandage|Scope|Sharpening|Weightstone|Stone$)",n): return "Engineering, kits & misc consumables"
  return "Other"
