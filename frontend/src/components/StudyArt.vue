<template>
  <svg viewBox="0 0 430 230" aria-hidden="true" fill="none">
    <defs>
      <linearGradient id="paper" x2=".8" y2=".8"><stop stop-color="white"/><stop offset="1" stop-color="#c4dbff"/></linearGradient>
      <linearGradient id="fold"><stop stop-color="#8faafa"/><stop offset=".3" stop-color="#e1edff"/><stop offset="1" stop-color="#fff"/></linearGradient>
      <linearGradient id="cover" x2=".7" y2="1"><stop stop-color="#8ff4ff"/><stop offset="1" stop-color="#475ddd"/></linearGradient>
      <linearGradient id="gold" x2="0" y2="1"><stop stop-color="#fff9bf"/><stop offset="1" stop-color="#ffb34f"/></linearGradient>
      <path id="shimmer" d="M0-15Q1-1 13 0Q1 1 0 15Q-1 1-13 0Q-1-1 0-15"/>
    </defs>
    <circle cx="236" cy="116" r="142" fill="#fff" opacity=".06"/>
    <circle cx="236" cy="116" r="109" fill="#fff" opacity=".08"/>
    <ellipse cx="224" cy="119" rx="192" ry="62" transform="rotate(-18 224 119)" stroke="#dee6ff" opacity=".65" stroke-dasharray="4 6"/>
    <g transform="translate(6 -10) rotate(-9 225 130)">
      <path d="M91 115L209 90L344 116L309 198L217 211L118 183Z" fill="#332aa2" opacity=".35"/>
      <path d="M90 100L213 111L339 92L326 179Q268 176 222 204Q169 171 104 176Z" fill="#2738aa" stroke="#a6edff" stroke-width="3"/>
      <path d="M96 95L217 115L335 89L322 172Q268 173 221 198Q164 168 110 169Z" fill="url(#cover)"/>
      <path d="M101 87Q154 76 218 110Q283 78 333 86L318 165Q263 165 221 193Q174 162 112 162Z" fill="#effaff" stroke="#95afee" stroke-width="2"/>
      <path d="M106 75Q169 70 218 106L221 191Q175 155 121 152Z" fill="url(#paper)"/>
      <path d="M218 106Q260 68 329 72L310 153Q263 156 221 191Z" fill="url(#fold)"/>
      <g stroke="#9bb6f8" stroke-width="4" stroke-linecap="round" opacity=".76">
        <path d="M130 99Q163 98 198 120M133 112Q167 112 198 133M136 126Q162 126 182 137"/>
        <path d="M246 116Q271 100 303 97M246 129Q270 114 300 111M245 142Q264 130 282 128"/>
      </g>
      <path d="M274 153L269 192L282 182L292 187L298 148Z" fill="url(#gold)"/>
    </g>
    <g transform="translate(201 44) rotate(-13)">
      <path d="M-44 10L-42 37Q3 60 45 31L44 4Z" fill="#2735b5"/>
      <path d="M-68 2L0-22L70 0L0 26Z" fill="url(#cover)" stroke="#d3fdff" stroke-width="2"/>
      <path d="M0 1L51 9V43" stroke="#ffe397" stroke-width="3" stroke-linejoin="round"/>
      <path d="M51 35L46 54H57Z" fill="url(#gold)"/>
      <ellipse rx="7" ry="4" fill="#ffdf76"/>
    </g>
    <use href="#shimmer" x="87" y="72" fill="#ffed9f"/><use href="#shimmer" x="326" y="47" fill="#fff"/>
    <use href="#shimmer" x="360" y="153" fill="#ffdd80"/><use href="#shimmer" x="160" y="198" fill="#93f0ff"/>
    <circle cx="65" cy="135" r="5" fill="#a1f1ff"/><circle cx="373" cy="85" r="5" fill="#ffe5ab"/>
  </svg>
</template>
