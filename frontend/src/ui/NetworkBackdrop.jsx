import React from "react";

const field = Array.from({ length: 48 }, (_, index) => {
  const column = index % 8, row = Math.floor(index / 8);
  return [18 + column * 139 + (index * 37 % 63), 20 + row * 154 + (index * 53 % 96)];
});

function DriftLayer({ layer }) {
  return <div className={"drift-track " + layer}>
    {[0, 1].map(tile => <svg key={tile} viewBox="0 0 1140 980" preserveAspectRatio="none">
      {field.filter((_, index) => (index % 2 === 0) === (layer === "near")).map(([x, y], index) =>
        <circle key={index} cx={x + 17} cy={(y + 63) % 980} r={layer === "near" ? 1.45 + (index % 3) * .3 : 1.05} />)}
    </svg>)}
  </div>;
}

export function NetworkBackdrop({ animated }) {
  return <>
    <svg className="network-atmosphere" viewBox="0 0 1140 980" preserveAspectRatio="none" aria-hidden="true">
      {field.filter((_, index) => index % 2 === 0).map(([x, y], index) =>
        <circle key={index} cx={x} cy={y} r={index % 3 === 0 ? 2 : 1.25} />)}
    </svg>
    <div className="network-drift" data-moving={animated} aria-hidden="true">
      <DriftLayer layer="far" />
      <DriftLayer layer="near" />
    </div>
  </>;
}
