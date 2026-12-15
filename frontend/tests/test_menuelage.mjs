// Projektliste (📁) bleibt am Handy im Bild — rein rechnerisch.
//   cd frontend && node tests/test_menuelage.mjs
import { menueLage } from "../src/menueLage.js";

let fehler = 0;
const pruefe = (was, ok, info = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : "  " + JSON.stringify(info)}`);
};
const handy = { w: 390, h: 640 };
const knopf = (left, top) => ({ left, right: left + 20, top, bottom: top + 20 });

const rechts = menueLage(knopf(370, 60), handy);
pruefe("📁 am rechten Rand: Liste endet im Bild", rechts.left + rechts.width <= 390 - 8 && rechts.left >= 8, rechts);
const links = menueLage(knopf(2, 60), handy);
pruefe("📁 am linken Rand: nicht über den Rand hinaus", links.left >= 8, links);
pruefe("Höhe bis zum unteren Rand", links.top + links.maxHeight <= 640, links);
const schmal = menueLage(knopf(100, 60), { w: 200, h: 640 });
pruefe("schmaler als die Liste: Breite passt sich an", schmal.width <= 184 && schmal.left >= 8, schmal);
const tief = menueLage(knopf(100, 560), handy);
pruefe("📁 weit unten: klappt nach oben auf", tief.bottom !== undefined && tief.top === undefined && tief.maxHeight > 400, tief);

console.log(fehler ? `\n${fehler} Fehler` : "\nalles grün");
process.exit(fehler ? 1 : 0);
