const { smartWrapTitle } = require('./src/titleWrap.ts');

const titles = [
  "接手大棚先别交定金·水电路没验清签完合同天天贴钱",
  "近期大宗农产品急采·1分钟不核对5项条件发货就亏",
  "合作种植合同漏写这句·政策补贴下来了也可能没你的份",
  "亲友想接手这类大棚项目·看这期核验日记教你一眼识破隐形风险",
  "档口老板急找产地一手货·基地对接前少核对这3条容易白忙一场",
  "承包土地前少算这3笔账·忙活一年可能白给别人打工",
];

for (const t of titles) {
  const res = smartWrapTitle(t);
  console.log("Title:", t);
  console.log("Lines:", res.lines);
  console.log("Max visual units:", res.maxVisualUnits);
  console.log();
}
