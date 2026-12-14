// Temporary: the Vote game is currently used for a 5-sake tasting.
// Index 0 = item 1. Reorder this list to change the tasting order.
export interface Sake {
  name: string;
  native?: string;
  maker: string;
  region: string;
  style: string;
  facts: string[];
}

export const SAKES: Sake[] = [
  {
    name: "Onnajōshu",
    native: "女城主",
    maker: "Iwamura Brewery (岩村醸造), est. 1787",
    region: "Iwamura, Ena · Gifu",
    style: "Served in a mini straw-wrapped barrel (komodaru)",
    facts: [
      "The name means “female castle lord”: Otsuya no Kata, aunt of Oda Nobunaga, defended Iwamura Castle herself after her husband died.",
      "Iwamura Castle is counted among Japan's three great mountain castles.",
      "Brewed with local Nanbu-style technique and subsoil water from the Kiso River.",
    ],
  },
  {
    name: "Ozeki Nigori with Yuzu",
    native: "大関 濁り酒 ゆず",
    maker: "Ozeki",
    region: "Made in California, with yuzu juice from Japan",
    style: "Cloudy (nigori) sake, about 9% ABV",
    facts: [
      "Sweet and creamy with a tart edge and a burst of fresh yuzu.",
      "Best served chilled; Ozeki suggests pairing it with dessert and fruit.",
      "Gluten-free, no preservatives.",
    ],
  },
  {
    name: "Tamanohikari Bizen Omachi 100%",
    native: "玉乃光 純米大吟醸 備前雄町",
    maker: "Tamanohikari Shuzō, since 1673",
    region: "Fushimi · Kyoto",
    style: "Junmai Daiginjo, about 16% ABV",
    facts: [
      "Made entirely from Bizen Omachi, an heirloom rice from Okayama and one of the oldest sake rice strains.",
      "The brewery makes only junmai and junmai daiginjo sake.",
      "The neck tag says Monde Selection Gold, 2025: three years in a row.",
    ],
  },
  {
    name: "Fukuju Junmai Ginjo",
    native: "福寿 純米吟醸",
    maker: "Kobe Shushinkan (神戸酒心館)",
    region: "Nada · Kobe, Hyogo",
    style: "Junmai Ginjo, rice polished to 60%, about 15% ABV",
    facts: [
      "Brewed with Miyamizu water, the famous spring water of the Nada sake district.",
      "Fruity nose, often described as ripe apricot or cherry, with a gentle rice umami.",
      "Retailers say a Fukuju sake was served at the Nobel Prize banquet.",
    ],
  },
  {
    name: "Enasan Pure “Shunyo”",
    native: "恵那山ピュア 純米大吟醸 春陽",
    maker: "Hazama Shuzō",
    region: "Nakatsugawa · Gifu",
    style: "Junmai Daiginjo",
    facts: [
      "Named after Mount Ena, whose underground water is used for brewing.",
      "The Pure line was created to dispel the idea that sake is hard to drink.",
      "The bottle has a “Youthful” tag on it.",
    ],
  },
];

export function sakeFor(item: number): Sake | undefined {
  return SAKES[item - 1];
}
