"use strict";
const avatars = (() => {
  const shapes = ["Orbit", "Pixel", "Vector", "Echo", "Atlas", "Pip"];
  const accessories = [
    "Sprout",
    "Glasses",
    "Fins",
    "Headphones",
    "Crown",
    "Nightcap",
    "None",
  ];
  // Only fixed artwork is used as markup. Operator labels and task text are assigned via textContent.
  function robot(i, profile) {
    const style = shapes.indexOf(profile.shape),
      kind = style < 0 ? i : style;
    const hat = accessories.includes(profile.hat)
      ? profile.hat
      : accessories[kind];
    const visor = [
      '<rect x="13" y="27" width="94" height="70" rx="35"/>',
      '<rect x="16" y="26" width="88" height="70" rx="19"/>',
      '<path d="M14 44 32 26H88L106 44V76L88 96H32L14 76Z"/>',
      '<rect x="17" y="24" width="86" height="74" rx="32"/>',
      '<path d="M15 56Q15 27 60 25Q105 27 105 56V65Q105 97 60 99Q15 97 15 65Z"/>',
      '<rect x="19" y="33" width="82" height="63" rx="30"/>',
    ][kind];
    const extras = {
      Sprout:
        '<path d="M53 29Q53 13 36 10Q38 23 53 22 M55 24Q61 5 78 7Q76 20 55 24" fill="white"/><circle cx="34" cy="8" r="4" fill="white"/>',
      Glasses:
        '<path d="M59 60h3M18 51h8m68 0h8" stroke="white"/><g fill="none" stroke="white" stroke-width="2.5"><rect x="25" y="47" width="32" height="24" rx="9"/><rect x="63" y="47" width="32" height="24" rx="9"/></g><path d="M53 26 48 14h24l-5 12" fill="white"/>',
      Fins: '<path d="m20 45-14-20 1 34 11 10m82-24 14-20-1 34-11 10" fill="white"/><path d="M46 27 59 12 74 27" fill="#bdbdbd"/>',
      Headphones:
        '<path d="M12 67V55a48 43 0 0 1 96 0v12" stroke="white" stroke-width="6"/><rect x="5" y="48" width="15" height="33" rx="7" fill="white"/><rect x="100" y="48" width="15" height="33" rx="7" fill="white"/><path d="M105 80q0 12-24 11" stroke="white"/><rect x="73" y="87" width="13" height="7" rx="3" fill="white"/>',
      Crown:
        '<ellipse cx="60" cy="13" rx="43" ry="8" stroke="white" stroke-width="1.5" transform="rotate(-8 60 13)"/><path d="m39 29-4-21 15 10L60 2l10 16L85 8l-4 21Z" fill="white"/><path d="m57 20 3-4 3 4-3 4Z" fill="black"/>',
      Nightcap:
        '<path d="M23 44Q36 3 82 17L109 33 84 31 92 46Q56 32 23 44" fill="#999"/><circle cx="110" cy="34" r="7" fill="white"/><path d="M24 44Q50 34 91 44" stroke="white" stroke-width="6"/>',
      None: "",
    };
    const eyes =
      profile.eyes === "Auto" || !profile.eyes
        ? ["Round", "Bars", "Sharp", "Happy", "Bars", "Round"][kind]
        : profile.eyes;
    const eyePaths = {
      Round:
        '<ellipse cx="41" cy="59" rx="5" ry="7"/><ellipse cx="79" cy="59" rx="5" ry="7"/>',
      Bars: '<rect x="37" y="51" width="8" height="15" rx="4"/><rect x="75" y="51" width="8" height="15" rx="4"/>',
      Sharp: '<path d="M33 53 49 58V64H36ZM87 53 71 58V64H84Z"/>',
      Happy:
        '<path d="M34 61q7-13 14 0m24 0q7-13 14 0" stroke="white" stroke-width="5" fill="none"/>',
    };
    return `<svg class="lhArt" viewBox="0 0 120 120" aria-hidden="true">
 <ellipse cx="60" cy="113" rx="36" ry="4" fill="#ffffff18" stroke="none"/>
 <g class="lhFloat"><g fill="#aaa"><rect x="38" y="81" width="44" height="29" rx="13"/><rect x="8" y="50" width="104" height="23" rx="8"/></g>
 <g class="lhHead"><g fill="#adadad" transform="translate(0 3)">${visor}</g><g fill="#fafafa">${visor}</g>
 <rect x="23" y="40" width="74" height="44" rx="${[22, 11, 9, 19, 20, 21][kind]}" fill="#101012" stroke="#000"/>
 <g stroke="none" fill="white" class="lhEyes"><g class="lhLook">${eyePaths[eyes] || eyePaths.Round}</g></g>
 <path class="lhMouth" d="${kind === 2 ? "M54 72h12" : "M53 70q7 8 14 0"}" stroke="white" stroke-width="3"/>
 <path class="lhSleep" d="M34 60q6 7 13 0m26 0q6 7 13 0" stroke="white" stroke-width="4"/>
 <path class="lhError" d="m36 55 9 9m0-9-9 9m39-9 9 9m0-9-9 9M54 74q6-7 12 0" stroke="white" stroke-width="3"/>
 <path class="lhScan" d="M29 58h62" stroke="white" stroke-width="2"/>
 ${extras[hat]}</g>
 <g class="lhKeys"><path d="M31 96h58l9 14H22Z" fill="#363638" stroke="white" stroke-width="1.4"/><path d="M35 101h50m-53 5h56" stroke="#fff" stroke-dasharray="3 4" stroke-width="2"/></g>
 <g fill="#eee"><rect class="lhHand" x="23" y="89" width="21" height="16" rx="8"/><rect class="lhHand second" x="76" y="89" width="21" height="16" rx="8"/></g>
 <g class="lhLens" stroke="white"><circle cx="80" cy="59" r="15" fill="#ffffff26"/><path d="m92 71 12 13" stroke-width="6"/></g>
 </g></svg>`;
  }
  return { shapes, accessories, robot };
})();
