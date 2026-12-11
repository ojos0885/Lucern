import React from "react";

export const SUBJECT_COVER_IDS = [
  "j_math",
  "h_math",
  "u_calc",
  "u_linalg",
  "u_prob",
  "j_phys",
  "h_phys",
  "j_chem",
  "h_chem",
  "h_bio",
  "general",
] as const;

export type SubjectCoverId = (typeof SUBJECT_COVER_IDS)[number];

export interface SubjectCoverPalette {
  ink: string;
  wash: string;
}

export const SUBJECT_COVER_TOKEN_MAP: Record<SubjectCoverId, SubjectCoverPalette> = {
  j_math: { ink: "var(--dt-subj-j-math)", wash: "var(--dt-subj-j-math-wash)" },
  h_math: { ink: "var(--dt-subj-h-math)", wash: "var(--dt-subj-h-math-wash)" },
  u_calc: { ink: "var(--dt-subj-u-calc)", wash: "var(--dt-subj-u-calc-wash)" },
  u_linalg: { ink: "var(--dt-subj-u-linalg)", wash: "var(--dt-subj-u-linalg-wash)" },
  u_prob: { ink: "var(--dt-subj-u-prob)", wash: "var(--dt-subj-u-prob-wash)" },
  j_phys: { ink: "var(--dt-subj-j-phys)", wash: "var(--dt-subj-j-phys-wash)" },
  h_phys: { ink: "var(--dt-subj-h-phys)", wash: "var(--dt-subj-h-phys-wash)" },
  j_chem: { ink: "var(--dt-subj-j-chem)", wash: "var(--dt-subj-j-chem-wash)" },
  h_chem: { ink: "var(--dt-subj-h-chem)", wash: "var(--dt-subj-h-chem-wash)" },
  h_bio: { ink: "var(--dt-subj-h-bio)", wash: "var(--dt-subj-h-bio-wash)" },
  general: { ink: "var(--primary)", wash: "var(--accent)" },
};

const ALIAS_MAP: Record<string, SubjectCoverId> = {
  j_math: "j_math",
  junior_math: "j_math",
  jmath: "j_math",
  h_math: "h_math",
  high_math: "h_math",
  hmath: "h_math",
  u_calc: "u_calc",
  ucalc: "u_calc",
  calculus: "u_calc",
  u_calculus: "u_calc",
  u_linalg: "u_linalg",
  ulinalg: "u_linalg",
  linalg: "u_linalg",
  linear_algebra: "u_linalg",
  u_prob: "u_prob",
  uprob: "u_prob",
  prob: "u_prob",
  probability: "u_prob",
  j_phys: "j_phys",
  jphys: "j_phys",
  junior_physics: "j_phys",
  h_phys: "h_phys",
  hphys: "h_phys",
  high_physics: "h_phys",
  j_chem: "j_chem",
  jchem: "j_chem",
  junior_chemistry: "j_chem",
  h_chem: "h_chem",
  hchem: "h_chem",
  high_chemistry: "h_chem",
  h_bio: "h_bio",
  hbio: "h_bio",
  bio: "h_bio",
  biology: "h_bio",
  high_biology: "h_bio",
  general: "general",
  pdf: "general",
  custom: "general",
  book: "general",
};

export function normalizeSubjectCoverId(subjectId?: string | null): SubjectCoverId {
  if (!subjectId) return "general";
  const key = subjectId.trim().toLowerCase().replace(/[\s-]+/g, "_");
  return ALIAS_MAP[key] ?? "general";
}

export interface SubjectCoverSvgProps {
  subjectId?: string | null;
  className?: string;
  title?: string;
}

function CoverBackdrop({ ink }: { ink: string }) {
  return (
    <path
      d="M28 45H292 M28 90H292 M28 135H292 M80 20V160 M160 20V160 M240 20V160"
      stroke={ink}
      strokeOpacity="0.12"
      strokeWidth="0.9"
    />
  );
}

function renderSubjectArt(id: SubjectCoverId, ink: string, wash: string) {
  switch (id) {
    case "j_math":
      return (
        <>
          <path d="M196 144 L272 144 A76 76 0 0 0 196 68 Z" fill={wash} />
          <path d="M46 136 Q106 38 166 136 Z" fill={wash} fillOpacity="0.72" />
          <circle cx="196" cy="96" r="46" stroke={ink} strokeWidth="1.6" />
          <polygon
            points="156,118 236,118 196,50"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <line x1="176" y1="38" x2="260" y2="86" stroke={ink} strokeWidth="1.4" strokeLinecap="round" />
          <path d="M196 59 L204 64 L199 72" stroke={ink} strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M46 136 Q106 38 166 136" stroke={ink} strokeWidth="1.6" strokeLinecap="round" />
          <line x1="106" y1="42" x2="106" y2="148" stroke={ink} strokeWidth="1.2" strokeDasharray="4 4" strokeOpacity="0.65" />
          <circle cx="106" cy="87" r="3.5" fill={ink} />
        </>
      );

    case "h_math":
      return (
        <>
          <rect x="30" y="24" width="130" height="66" rx="4" fill={wash} fillOpacity="0.65" />
          <polygon points="104,90 216,90 198,46" fill={wash} />
          <ellipse cx="160" cy="90" rx="86" ry="48" stroke={ink} strokeWidth="1.6" />
          <polyline
            points="104,90 198,46 216,90"
            stroke={ink}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <line x1="148" y1="24" x2="254" y2="72" stroke={ink} strokeWidth="1.4" strokeLinecap="round" />
          <path
            d="M46 142 Q86 116 126 142 T206 142 T276 142"
            stroke={ink}
            strokeWidth="1.3"
            strokeDasharray="4 3"
            strokeLinecap="round"
          />
          <circle cx="104" cy="90" r="2.5" fill={ink} />
          <circle cx="216" cy="90" r="2.5" fill={ink} />
          <circle cx="198" cy="46" r="3.5" fill={ink} />
          <text x="90" y="106" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11">
            {"F"}
            <tspan dy="2.5" fontSize="8">{"1"}</tspan>
          </text>
          <text x="210" y="106" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11">
            {"F"}
            <tspan dy="2.5" fontSize="8">{"2"}</tspan>
          </text>
        </>
      );

    case "u_calc":
      return (
        <>
          <path d="M74 144 L74 114 C118 110 146 56 234 46 L234 144 Z" fill={wash} />
          <rect x="170" y="64" width="32" height="80" fill={wash} stroke={ink} strokeOpacity="0.45" strokeWidth="1" />
          <path
            d="M74 144 V116 H106 V104 H138 V86 H170 V64 H202 V50 H234 V144"
            stroke={ink}
            strokeWidth="1.3"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path d="M46 126 C104 126 146 52 270 42" stroke={ink} strokeWidth="1.6" strokeLinecap="round" />
          <line x1="126" y1="98" x2="246" y2="34" stroke={ink} strokeWidth="1.3" strokeDasharray="4 3" strokeLinecap="round" />
          <circle cx="186" cy="66" r="7" stroke={ink} strokeOpacity="0.3" strokeWidth="1.2" />
          <circle cx="186" cy="66" r="3.5" fill={ink} />
        </>
      );

    case "u_linalg":
      return (
        <>
          <polygon points="88,136 184,116 232,52 136,72" fill={wash} />
          <path
            d="M120 129 L168 65 M152 122 L200 58 M112 104 L208 84"
            stroke={ink}
            strokeOpacity="0.32"
            strokeWidth="1"
          />
          <polygon
            points="88,136 184,116 232,52 136,72"
            stroke={ink}
            strokeWidth="1.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <line x1="58" y1="152" x2="268" y2="32" stroke={ink} strokeWidth="1.2" strokeDasharray="5 4" strokeLinecap="round" />
          <path
            d="M88 136 L184 116 M174 113 L184 116 L176 123"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M88 136 L136 72 M127 77 L136 72 L135 83"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="232" cy="52" r="3.5" fill={ink} />
          <text x="190" y="128" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11">
            {"e"}
            <tspan dy="2.5" fontSize="8">{"1"}</tspan>
          </text>
          <text x="122" y="64" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11">
            {"e"}
            <tspan dy="2.5" fontSize="8">{"2"}</tspan>
          </text>
        </>
      );

    case "u_prob":
      return (
        <>
          <path d="M88 142 C112 140 126 42 152 42 C178 42 192 140 216 142 Z" fill={wash} />
          <path
            d="M216 142 C232 140 244 134 264 142 Z"
            fill={wash}
            stroke={ink}
            strokeOpacity="0.5"
            strokeWidth="1"
          />
          <path d="M44 142 C92 142 118 42 152 42 C186 42 212 142 260 142" stroke={ink} strokeWidth="1.6" strokeLinecap="round" />
          <path
            d="M124 142 C164 142 184 78 214 78 C244 78 260 142 284 142"
            stroke={ink}
            strokeWidth="1.3"
            strokeOpacity="0.65"
            strokeDasharray="4 3"
            strokeLinecap="round"
          />
          <path d="M114 80 V146 M190 80 V146" stroke={ink} strokeWidth="1.2" strokeDasharray="3 3" strokeLinecap="round" />
          <line x1="38" y1="142" x2="286" y2="142" stroke={ink} strokeWidth="1.3" strokeLinecap="round" />
          <circle cx="152" cy="42" r="3.5" fill={ink} />
          <text x="148" y="159" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11.5">
            {"μ"}
          </text>
          <text x="187" y="159" fill={ink} fontFamily="Georgia, serif" fontStyle="italic" fontSize="11.5">
            {"σ"}
          </text>
        </>
      );

    case "j_phys":
      return (
        <>
          <path d="M160 32 Q184 90 160 148 Q136 90 160 32 Z" fill={wash} />
          <polygon points="160,54 246,90 160,126" fill={wash} fillOpacity="0.72" />
          <path d="M160 32 Q184 90 160 148 Q136 90 160 32 Z" stroke={ink} strokeWidth="1.6" strokeLinejoin="round" />
          <polyline
            points="54,54 160,54 274,102"
            stroke={ink}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <polyline
            points="54,126 160,126 274,78"
            stroke={ink}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path d="M74 84 V96 M246 84 V96" stroke={ink} strokeWidth="1.3" strokeLinecap="round" />
          <polygon points="88,154 100,136 112,154" stroke={ink} strokeWidth="1.4" strokeLinejoin="round" />
          <line x1="60" y1="136" x2="140" y2="136" stroke={ink} strokeWidth="1.6" strokeLinecap="round" />
          <circle cx="246" cy="90" r="3.5" fill={ink} />
        </>
      );

    case "h_phys":
      return (
        <>
          <path d="M172 34 A56 56 0 1 1 172 146 Z" fill={wash} />
          <circle cx="104" cy="90" r="36" fill={wash} fillOpacity="0.58" />
          <path
            d="M84 56 A42 42 0 0 1 84 124 M96 42 A60 60 0 0 1 96 138 M124 62 A34 34 0 0 0 124 118"
            stroke={ink}
            strokeWidth="1.5"
            strokeLinecap="round"
          />
          <path d="M172 140 A50 50 0 1 0 172 40" stroke={ink} strokeWidth="1.6" strokeLinecap="round" />
          <path
            d="M172 40 L238 40 M228 35 L238 40 L228 45"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M200 72 L208 80 M208 72 L200 80 M222 102 L230 110 M230 102 L222 110"
            stroke={ink}
            strokeWidth="1.2"
            strokeLinecap="round"
          />
          <circle cx="172" cy="40" r="3.5" fill={ink} />
        </>
      );

    case "j_chem":
      return (
        <>
          <circle cx="160" cy="100" r="58" fill={wash} fillOpacity="0.62" />
          <path d="M126 106 Q160 114 194 106 L210 140 Q212 148 202 148 H118 Q108 148 110 140 Z" fill={wash} />
          <path
            d="M142 36 H178 M146 36 V68 L110 138 Q106 148 118 148 H202 Q214 148 210 138 L174 68 V36"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path d="M126 106 Q143 100 160 106 T194 106" stroke={ink} strokeWidth="1.4" strokeLinecap="round" />
          <circle cx="148" cy="126" r="4" stroke={ink} strokeWidth="1.3" />
          <circle cx="168" cy="118" r="3" stroke={ink} strokeWidth="1.3" />
          <circle cx="158" cy="90" r="2.5" stroke={ink} strokeWidth="1.3" />
          <path
            d="M74 90 A34 34 0 1 1 94 120 M62 90 A46 46 0 0 1 108 44"
            stroke={ink}
            strokeWidth="1.2"
            strokeDasharray="4 3"
            strokeLinecap="round"
          />
          <circle cx="108" cy="44" r="3.5" fill={ink} />
        </>
      );

    case "h_chem":
      return (
        <>
          <polygon points="104,48 140,69 140,111 104,132 68,111 68,69" fill={wash} />
          <rect x="208" y="42" width="26" height="104" fill={wash} fillOpacity="0.82" />
          <polygon
            points="104,48 140,69 140,111 104,132 68,111 68,69"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <circle cx="104" cy="90" r="21" stroke={ink} strokeWidth="1.4" strokeDasharray="5 3" />
          <path
            d="M140 69 C158 52 172 62 158 76 C172 90 158 100 140 83"
            stroke={ink}
            strokeWidth="1.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M192 140 C218 138 224 128 232 90 C240 52 248 44 278 42"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
          />
          <path d="M184 146 H282 M194 34 V152" stroke={ink} strokeWidth="1.2" strokeLinecap="round" />
          <circle cx="232" cy="90" r="3.5" fill={ink} />
        </>
      );

    case "h_bio":
      return (
        <>
          <ellipse cx="242" cy="48" rx="42" ry="20" fill={wash} />
          <path d="M72 90 C96 42 128 42 152 90 C128 138 96 138 72 90 Z" fill={wash} fillOpacity="0.85" />
          <path
            d="M56 90 C84 40 120 40 148 90 C176 140 212 140 240 90 C252 68 264 60 274 60"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
          />
          <path
            d="M56 90 C84 140 120 140 148 90 C176 40 212 40 240 90 C252 112 264 120 274 120"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
          />
          <path
            d="M84 58 V122 M102 52 V128 M120 58 V122 M176 58 V122 M194 52 V128 M212 58 V122"
            stroke={ink}
            strokeWidth="1.3"
            strokeLinecap="round"
          />
          <path d="M224 44 H260 M228 52 H256" stroke={ink} strokeWidth="1.2" strokeLinecap="round" />
          <path d="M40 150 Q160 134 280 150" stroke={ink} strokeWidth="1.3" strokeDasharray="3 4" strokeLinecap="round" />
          <circle cx="148" cy="90" r="3.5" fill={ink} />
        </>
      );

    case "general":
    default:
      return (
        <>
          <polygon points="160,42 254,42 254,136 160,136" fill={wash} />
          <path d="M66 136 A72 72 0 0 1 138 64 L138 136 Z" fill={wash} fillOpacity="0.72" />
          <path
            d="M66 42 H152 Q160 42 160 50 V142 Q160 136 152 136 H66 Z"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M254 42 H168 Q160 42 160 50 V142 Q160 136 168 136 H254 Z"
            stroke={ink}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <line x1="56" y1="142" x2="264" y2="142" stroke={ink} strokeWidth="1.4" strokeLinecap="round" />
          <path
            d="M82 68 H134 M82 86 H122 M178 72 L198 60 L216 82 L236 58"
            stroke={ink}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <polygon points="220,42 234,42 234,74 227,66 220,74" stroke={ink} strokeWidth="1.3" strokeLinejoin="round" />
          <circle cx="236" cy="58" r="3.5" fill={ink} />
        </>
      );
  }
}

export function SubjectCoverSvg({ subjectId, className, title }: SubjectCoverSvgProps) {
  const normalized = normalizeSubjectCoverId(subjectId);
  const { ink, wash } = SUBJECT_COVER_TOKEN_MAP[normalized];

  return (
    <svg
      viewBox="0 0 320 180"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      data-subject-cover={normalized}
      role={title ? "img" : undefined}
      aria-label={title || undefined}
      aria-hidden={title ? undefined : true}
    >
      {title ? <title>{title}</title> : null}
      <CoverBackdrop ink={ink} />
      {renderSubjectArt(normalized, ink, wash)}
    </svg>
  );
}

export default SubjectCoverSvg;
