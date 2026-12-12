"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { buildFigureCropUrl } from "./transport/knowledge-sheet-client";
import { getFigureConfidenceTier, hasRealFigureCrop, type FigureCropRef } from "./types";

export type SchematicKey =
  | "satellite"
  | "kinematicsGraphs"
  | "projectile"
  | "wave"
  | "waterJet"
  | "blockCart"
  | "sandDrop"
  | "loopTrack"
  | "circuitInner"
  | "circuitOuter"
  | "circuitHalfI"
  | "circuitHalfU"
  | "circuitDivider"
  | "circuitMeterMod";

export function resolveSchematicKey(fig?: FigureCropRef | null): SchematicKey | null {
  if (!fig) return null;
  const text = `${fig.figureLabel ?? ""} ${fig.caption ?? ""}`.trim();
  if (!text) return null;
  if (/同步卫星|satellite/i.test(text)) return "satellite";
  if (/s-t|v-t|纸带|kinematics/i.test(text)) return "kinematicsGraphs";
  if (/平抛|projectile/i.test(text)) return "projectile";
  if (/简谐|波形|wave/i.test(text)) return "wave";
  if (/水枪|water/i.test(text)) return "waterJet";
  if (/滑块|小车|cart/i.test(text)) return "blockCart";
  if (/铅球|落沙|sand/i.test(text)) return "sandDrop";
  if (/圆轨道|loop/i.test(text)) return "loopTrack";
  if (/内接|inner/i.test(text)) return "circuitInner";
  if (/外接|outer/i.test(text)) return "circuitOuter";
  if (/电流半偏|half.?i/i.test(text)) return "circuitHalfI";
  if (/电压半偏|half.?u/i.test(text)) return "circuitHalfU";
  if (/限流|分压|divider/i.test(text)) return "circuitDivider";
  if (/改装|meter/i.test(text)) return "circuitMeterMod";
  return null;
}

export function SchematicSvg({ schematicKey }: { schematicKey: SchematicKey }) {
  const { t } = useTranslation();

  switch (schematicKey) {
    case "satellite":
      return (
        <svg
          viewBox="0 0 176 74"
          width="166"
          height="70"
          aria-label={t("knowledgeSheet.schematic.satellite", {
            defaultValue: "同步卫星信号传播示意图",
          })}
        >
          <circle cx="38" cy="40" r="22" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1.2" />
          <text
            x="34"
            y="48"
            textAnchor="middle"
            fontSize="10"
            fill="var(--ks-svg-stroke)"
            fontFamily="var(--dt-font-ui)"
          >
            {t("knowledgeSheet.schematic.earth", { defaultValue: "地球" })}
          </text>
          <line x1="38" y1="40" x2="146" y2="40" stroke="var(--ks-svg-stroke)" strokeWidth="1" />
          <line x1="38" y1="40" x2="54" y2="23" stroke="var(--ks-svg-stroke)" strokeWidth="1" />
          <line
            x1="54"
            y1="23"
            x2="146"
            y2="40"
            stroke="var(--ks-svg-accent)"
            strokeWidth="1.25"
            strokeDasharray="3 2"
          />
          <circle cx="54" cy="23" r="2.5" fill="var(--ks-svg-accent)" />
          <rect x="142" y="36" width="8" height="8" rx="1.5" fill="var(--ks-svg-info)" />
          <path d="M 55 40 A 17 17 0 0 0 49 28" fill="none" stroke="var(--ks-svg-muted)" strokeWidth="0.9" />
          <text x="64" y="37" fontSize="9" fill="var(--ks-svg-muted)">{"30°"}</text>
          <text x="41" y="29" textAnchor="end" fontSize="9" fill="var(--ks-svg-stroke)" fontStyle="italic">R</text>
          <text x="98" y="25" fontSize="9.5" fill="var(--ks-svg-accent)" fontStyle="italic">L</text>
          <text x="95" y="51" fontSize="9.5" fill="var(--ks-svg-stroke)" fontStyle="italic">h</text>
          <text x="61" y="13" fontSize="9.5" fill="var(--ks-svg-stroke)">
            {t("knowledgeSheet.schematic.groundStation", { defaultValue: "地面站" })}
          </text>
          <text x="146" y="28" textAnchor="middle" fontSize="9.5" fill="var(--ks-svg-info)">
            {t("knowledgeSheet.schematic.geoSat", { defaultValue: "同步卫星" })}
          </text>
        </svg>
      );

    case "kinematicsGraphs":
      return (
        <svg
          viewBox="0 0 178 136"
          width="170"
          height="130"
          aria-label={t("knowledgeSheet.schematic.kinematics", {
            defaultValue: "匀变速直线运动 s-t 与 v-t 图象及纸带示意",
          })}
        >
          <g transform="translate(8,8)">
            <line x1="12" y1="46" x2="12" y2="4" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
            <line x1="8" y1="42" x2="68" y2="42" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
            <path d="M 12 42 Q 38 40, 60 10" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1.4" />
            <text x="2" y="10" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">s</text>
            <text x="71" y="45" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">t</text>
            <text x="38" y="58" textAnchor="middle" fontSize="8.8" fill="var(--ks-svg-muted)">
              {t("knowledgeSheet.schematic.slopeV", { defaultValue: "斜率 = v" })}
            </text>
          </g>
          <g transform="translate(94,8)">
            <line x1="12" y1="46" x2="12" y2="4" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
            <line x1="8" y1="42" x2="68" y2="42" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
            <polygon
              points="12,42 12,28 60,10 60,42"
              fill="var(--ks-svg-accent)"
              fillOpacity={0.12}
            />
            <line x1="12" y1="28" x2="60" y2="10" stroke="var(--ks-svg-accent)" strokeWidth="1.4" />
            <text x="2" y="10" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">v</text>
            <text x="71" y="45" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">t</text>
            <text x="38" y="58" textAnchor="middle" fontSize="8.8" fill="var(--ks-svg-muted)">
              {t("knowledgeSheet.schematic.areaS", { defaultValue: "面积 = 位移 s" })}
            </text>
          </g>
          <g transform="translate(8,84)">
            <rect x="2" y="10" width="160" height="20" rx="2" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1" />
            <circle cx="10" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <circle cx="24" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <circle cx="44" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <circle cx="71" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <circle cx="106" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <circle cx="150" cy="20" r="2" fill="var(--ks-svg-stroke)" />
            <text x="10" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">A</text>
            <text x="24" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">B</text>
            <text x="44" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">C</text>
            <text x="71" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">D</text>
            <text x="106" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">E</text>
            <text x="150" y="7" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-muted)">F</text>
            <text x="17" y="41" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"s₁"}</text>
            <text x="34" y="41" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"s₂"}</text>
            <text x="58" y="41" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"s₃"}</text>
            <text x="89" y="41" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"s₄"}</text>
            <text x="128" y="41" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"s₅"}</text>
          </g>
        </svg>
      );

    case "projectile":
      return (
        <svg
          viewBox="0 0 182 96"
          width="168"
          height="89"
          aria-label={t("knowledgeSheet.schematic.projectile", {
            defaultValue: "平抛运动轨迹与速度矢量分解图",
          })}
        >
          <line x1="16" y1="14" x2="108" y2="14" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="16" y1="14" x2="16" y2="86" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <text x="111" y="17" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">x</text>
          <text x="8" y="88" fontSize="9.5" fontStyle="italic" fill="var(--ks-svg-stroke)">y</text>
          <path d="M 16 14 Q 68 18, 92 80" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1.5" />
          <line x1="16" y1="14" x2="44" y2="14" stroke="var(--ks-svg-info)" strokeWidth="1.5" />
          <text x="36" y="10" fontSize="9" fill="var(--ks-svg-info)" fontStyle="italic">{"v₀"}</text>
          <g transform="translate(116,18)">
            <line x1="4" y1="12" x2="48" y2="12" stroke="var(--ks-svg-info)" strokeWidth="1.3" />
            <line
              x1="48"
              y1="12"
              x2="48"
              y2="62"
              stroke="var(--ks-svg-muted)"
              strokeWidth="1.1"
              strokeDasharray="2.5 2"
            />
            <line x1="4" y1="12" x2="48" y2="62" stroke="var(--ks-svg-accent)" strokeWidth="1.4" />
            <path d="M 20 12 A 16 16 0 0 1 15 24" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="0.9" />
            <text x="24" y="8" fontSize="9" fill="var(--ks-svg-info)" fontStyle="italic">{"v₀"}</text>
            <text x="21" y="23" fontSize="9" fill="var(--ks-svg-stroke)" fontStyle="italic">θ</text>
            <text x="51" y="40" fontSize="8.5" fill="var(--ks-svg-muted)">{"gt"}</text>
            <text x="20" y="54" fontSize="9.5" fill="var(--ks-svg-accent)" fontStyle="italic">{"vₜ"}</text>
          </g>
        </svg>
      );

    case "wave":
      return (
        <svg
          viewBox="0 0 176 76"
          width="168"
          height="72"
          aria-label={t("knowledgeSheet.schematic.wave", {
            defaultValue: "简谐振动与机械波波形图",
          })}
        >
          <line x1="20" y1="38" x2="164" y2="38" stroke="var(--ks-svg-stroke)" strokeWidth="1" />
          <line x1="24" y1="10" x2="24" y2="66" stroke="var(--ks-svg-stroke)" strokeWidth="1" />
          <line x1="21.5" y1="18.5" x2="24" y2="18.5" stroke="var(--ks-svg-muted)" strokeWidth="0.9" />
          <line x1="21.5" y1="57.5" x2="24" y2="57.5" stroke="var(--ks-svg-muted)" strokeWidth="0.9" />
          <path
            d="M 24 38 C 35 12, 47 12, 58 38 C 69 64, 81 64, 92 38 C 103 12, 115 12, 126 38 C 137 64, 149 64, 160 38"
            fill="none"
            stroke="var(--ks-svg-accent)"
            strokeWidth="1.5"
          />
          <line
            x1="41"
            y1="18.5"
            x2="109"
            y2="18.5"
            stroke="var(--ks-svg-info)"
            strokeWidth="1"
            strokeDasharray="2.5 2"
          />
          <circle cx="41" cy="18.5" r="2.2" fill="var(--ks-svg-info)" />
          <circle cx="109" cy="18.5" r="2.2" fill="var(--ks-svg-info)" />
          <text x="75" y="13.5" textAnchor="middle" fontSize="9.5" fill="var(--ks-svg-info)">
            {t("knowledgeSheet.schematic.inPhaseLambda", { defaultValue: "λ (同相)" })}
          </text>
          <text x="19" y="21.5" textAnchor="end" fontSize="8.5" fill="var(--ks-svg-muted)">{"+A"}</text>
          <text x="19" y="60.5" textAnchor="end" fontSize="8.5" fill="var(--ks-svg-muted)">{"-A"}</text>
          <text x="166" y="41" fontSize="9" fontStyle="italic" fill="var(--ks-svg-stroke)">x</text>
        </svg>
      );

    case "waterJet":
      return (
        <svg
          viewBox="0 0 116 56"
          width="112"
          height="54"
          aria-label={t("knowledgeSheet.schematic.waterJet", {
            defaultValue: "水枪微元水柱冲力模型",
          })}
        >
          <rect
            x="86"
            y="6"
            width="10"
            height="44"
            fill="var(--ks-svg-stroke)"
            fillOpacity={0.12}
            stroke="var(--ks-svg-stroke)"
            strokeWidth="1.1"
          />
          <ellipse
            cx="26"
            cy="28"
            rx="6"
            ry="11"
            fill="var(--ks-svg-info)"
            fillOpacity={0.12}
            stroke="var(--ks-svg-info)"
            strokeWidth="1.1"
          />
          <line x1="26" y1="17" x2="78" y2="17" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <line x1="26" y1="39" x2="78" y2="39" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <path d="M 78 17 A 6 11 0 0 1 78 39" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <line x1="36" y1="28" x2="66" y2="28" stroke="var(--ks-svg-accent)" strokeWidth="1.4" />
          <polygon points="66,25 73,28 66,31" fill="var(--ks-svg-accent)" />
          <text x="50" y="13" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-info)">
            {t("knowledgeSheet.schematic.waterJetDim", { defaultValue: "L = vΔt, 截面 S" })}
          </text>
          <text x="52" y="51" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"F = ρSv²"}</text>
        </svg>
      );

    case "blockCart":
      return (
        <svg
          viewBox="0 0 118 66"
          width="114"
          height="64"
          aria-label={t("knowledgeSheet.schematic.blockCart", {
            defaultValue: "滑块平板小车 v-t 与过程示意",
          })}
        >
          <line x1="12" y1="52" x2="12" y2="8" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="8" y1="48" x2="108" y2="48" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="12" y1="15" x2="74" y2="30" stroke="var(--ks-svg-accent)" strokeWidth="1.4" />
          <line x1="12" y1="48" x2="74" y2="30" stroke="var(--ks-svg-info)" strokeWidth="1.4" />
          <line x1="74" y1="30" x2="102" y2="30" stroke="var(--ks-svg-stroke)" strokeWidth="1.3" />
          <line
            x1="74"
            y1="30"
            x2="74"
            y2="48"
            stroke="var(--ks-svg-muted)"
            strokeWidth="0.9"
            strokeDasharray="2 2"
          />
          <text x="3" y="13" fontSize="8.5" fontStyle="italic" fill="var(--ks-svg-stroke)">v</text>
          <text x="106" y="57" fontSize="8.5" fontStyle="italic" fill="var(--ks-svg-stroke)">t</text>
          <text x="38" y="17" fontSize="8" fill="var(--ks-svg-accent)">
            {t("knowledgeSheet.schematic.blockM", { defaultValue: "滑块 m" })}
          </text>
          <text x="44" y="45" fontSize="8" fill="var(--ks-svg-info)">
            {t("knowledgeSheet.schematic.cartM", { defaultValue: "小车 M" })}
          </text>
          <text x="88" y="26" textAnchor="middle" fontSize="8" fill="var(--ks-svg-stroke)">
            {t("knowledgeSheet.schematic.vCommon", { defaultValue: "v共" })}
          </text>
        </svg>
      );

    case "sandDrop":
      return (
        <svg
          viewBox="0 0 116 68"
          width="112"
          height="66"
          aria-label={t("knowledgeSheet.schematic.sandDrop", {
            defaultValue: "铅球下落陷沙模型",
          })}
        >
          <circle cx="38" cy="11" r="4" fill="var(--ks-svg-stroke)" />
          <line
            x1="38"
            y1="15"
            x2="38"
            y2="57"
            stroke="var(--ks-svg-accent)"
            strokeWidth="1.2"
            strokeDasharray="3 2"
          />
          <line x1="14" y1="42" x2="98" y2="42" stroke="var(--ks-svg-stroke)" strokeWidth="1.2" />
          <rect x="14" y="42" width="84" height="20" fill="var(--ks-svg-accent)" fillOpacity={0.08} />
          <circle cx="38" cy="56" r="4" fill="var(--ks-svg-accent)" />
          <text x="20" y="14" fontSize="8.5" fill="var(--ks-svg-stroke)">A</text>
          <text x="20" y="39" fontSize="8.5" fill="var(--ks-svg-stroke)">B</text>
          <text x="20" y="59" fontSize="8.5" fill="var(--ks-svg-accent)">C</text>
          <text x="64" y="29" fontSize="8.5" fill="var(--ks-svg-muted)">{"h = 5 m"}</text>
          <text x="64" y="55" fontSize="8.5" fill="var(--ks-svg-accent)">{"d = 0.2 m"}</text>
        </svg>
      );

    case "loopTrack":
      return (
        <svg
          viewBox="-4 0 122 68"
          width="114"
          height="64"
          aria-label={t("knowledgeSheet.schematic.loopTrack", {
            defaultValue: "斜面进入竖直光滑圆轨道过最高点模型",
          })}
        >
          <path d="M 10 12 L 54 56 L 94 56" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1.3" />
          <circle cx="72" cy="36" r="20" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.4" />
          <circle cx="14" cy="15" r="3.2" fill="var(--ks-svg-accent)" />
          <circle cx="72" cy="16" r="3.2" fill="var(--ks-svg-accent)" />
          <line
            x1="10"
            y1="12"
            x2="10"
            y2="56"
            stroke="var(--ks-svg-muted)"
            strokeWidth="0.9"
            strokeDasharray="2 2"
          />
          <text x="16" y="10" fontSize="8.5" fill="var(--ks-svg-stroke)">A</text>
          <text x="72" y="65" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-stroke)">B</text>
          <text x="72" y="11" textAnchor="middle" fontSize="8.5" fill="var(--ks-svg-accent)">{"C (v=√gR)"}</text>
          <text x="1" y="38" fontSize="8.5" fill="var(--ks-svg-muted)">h</text>
          <text x="79" y="39" fontSize="8.5" fill="var(--ks-svg-info)">R</text>
        </svg>
      );

    case "circuitInner":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <line x1="2" y1="18" x2="12" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <circle cx="17" cy="18" r="5" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <text x="17" y="20.5" textAnchor="middle" fontSize="6.8" fill="var(--ks-svg-info)" fontWeight="700">A</text>
          <line x1="22" y1="18" x2="29" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <rect x="29" y="14" width="16" height="8" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="45" y1="18" x2="56" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <polyline points="8,18 8,6 24,6" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <polyline points="34,6 50,6 50,18" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <circle cx="29" cy="6" r="5" fill="var(--ks-sheet-bg)" stroke="var(--ks-svg-accent)" strokeWidth="1.1" />
          <text x="29" y="8.5" textAnchor="middle" fontSize="6.8" fill="var(--ks-svg-accent)" fontWeight="700">V</text>
        </svg>
      );

    case "circuitOuter":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <line x1="2" y1="18" x2="10" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <circle cx="15" cy="18" r="5" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <text x="15" y="20.5" textAnchor="middle" fontSize="6.8" fill="var(--ks-svg-info)" fontWeight="700">A</text>
          <line x1="20" y1="18" x2="28" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <rect x="28" y="14" width="16" height="8" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="44" y1="18" x2="56" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <polyline points="24,18 24,6 31,6" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <polyline points="41,6 48,6 48,18" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <circle cx="36" cy="6" r="5" fill="var(--ks-sheet-bg)" stroke="var(--ks-svg-accent)" strokeWidth="1.1" />
          <text x="36" y="8.5" textAnchor="middle" fontSize="6.8" fill="var(--ks-svg-accent)" fontWeight="700">V</text>
        </svg>
      );

    case "circuitHalfI":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <line x1="2" y1="18" x2="22" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <circle cx="29" cy="18" r="5" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <text x="29" y="20.5" textAnchor="middle" fontSize="6.6" fill="var(--ks-svg-info)" fontWeight="700">G</text>
          <line x1="34" y1="18" x2="56" y2="18" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <polyline points="14,18 14,6 22,6" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <rect x="22" y="3" width="14" height="6" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <polyline points="36,6 44,6 44,18" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <text x="29" y="8" textAnchor="middle" fontSize="5.6" fill="var(--ks-svg-accent)">{"R₂"}</text>
        </svg>
      );

    case "circuitHalfU":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <line x1="2" y1="16" x2="10" y2="16" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <circle cx="16" cy="16" r="5" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <text x="16" y="18.5" textAnchor="middle" fontSize="6.6" fill="var(--ks-svg-info)" fontWeight="700">V</text>
          <line x1="21" y1="16" x2="29" y2="16" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <rect x="29" y="12" width="16" height="8" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1.1" />
          <text x="37" y="18" textAnchor="middle" fontSize="5.8" fill="var(--ks-svg-accent)">{"R₀"}</text>
          <line x1="45" y1="16" x2="56" y2="16" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <polyline
            points="26,16 26,6 48,6 48,16"
            fill="none"
            stroke="var(--ks-svg-muted)"
            strokeWidth="0.9"
            strokeDasharray="2 1.5"
          />
        </svg>
      );

    case "circuitDivider":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <rect x="6" y="19" width="44" height="5" fill="none" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <line x1="28" y1="11" x2="28" y2="19" stroke="var(--ks-svg-accent)" strokeWidth="1.1" />
          <polyline points="25,16 28,19 31,16" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1" />
          <polyline points="6,19 6,6 18,6" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1" />
          <rect x="18" y="3" width="16" height="6" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <polyline points="34,6 42,6 42,11 28,11" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1" />
        </svg>
      );

    case "circuitMeterMod":
      return (
        <svg viewBox="0 0 58 28" width="52" height="25" aria-hidden="true">
          <line x1="2" y1="14" x2="11" y2="14" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <circle cx="17" cy="14" r="5" fill="none" stroke="var(--ks-svg-info)" strokeWidth="1.1" />
          <text x="17" y="16.5" textAnchor="middle" fontSize="6.6" fill="var(--ks-svg-info)" fontWeight="700">G</text>
          <line x1="22" y1="14" x2="31" y2="14" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
          <rect x="31" y="10" width="15" height="8" fill="none" stroke="var(--ks-svg-accent)" strokeWidth="1.1" />
          <text x="38.5" y="16" textAnchor="middle" fontSize="5.8" fill="var(--ks-svg-accent)">
            {t("knowledgeSheet.schematic.rSeries", { defaultValue: "R串" })}
          </text>
          <line x1="46" y1="14" x2="56" y2="14" stroke="var(--ks-svg-stroke)" strokeWidth="1.1" />
        </svg>
      );
  }
}

export function figureCaption(figure: FigureCropRef): string {
  const caption = figure.caption?.trim() ?? "";
  const label = figure.figureLabel?.trim() ?? "";
  if (!caption || !label) return caption || label;
  const key = (text: string) => text.normalize("NFKC").toLowerCase().replace(/[\s\p{P}]+/gu, "");
  const prefix = key(label);
  const normalized = key(caption);
  return prefix && normalized.startsWith(prefix) && !/\d/.test(normalized.charAt(prefix.length))
    ? caption : `${label} ${caption}`;
}

export function FigureCropRenderer({
  figureCrop,
  materialId,
  compact = false,
  eager = false,
  isPrintMode = false,
}: {
  figureCrop?: FigureCropRef | null;
  materialId?: string;
  compact?: boolean;
  eager?: boolean;
  isPrintMode?: boolean;
}) {
  const { t } = useTranslation();
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const shouldLoadEager = Boolean(eager || isPrintMode);

  if (!figureCrop) return null;
  if (hasRealFigureCrop(figureCrop) && getFigureConfidenceTier(figureCrop) !== "high") return null;
  const schematicKey =
    figureCrop.track === "inline_svg_schematic"
      ? resolveSchematicKey(figureCrop)
      : null;

  if (schematicKey) {
    return (
      <>
        <SchematicSvg schematicKey={schematicKey} />
        {!compact && figureCrop.caption ? (
          <div className="ks-fig-caption">{figureCaption(figureCrop)}</div>
        ) : null}
      </>
    );
  }

  const resolvedMaterialId = figureCrop.materialId || materialId || "";
  const cropUrl =
    figureCrop.track !== "inline_svg_schematic" &&
    hasRealFigureCrop(figureCrop) &&
    resolvedMaterialId
      ? buildFigureCropUrl(resolvedMaterialId, figureCrop)
      : "";

  if (cropUrl && failedUrl !== cropUrl) {
    const altText =
      figureCrop.caption ||
      figureCrop.figureLabel ||
      t("knowledgeSheet.figureCropAlt", {
        defaultValue: "Source textbook figure",
      });
    return (
      <figure className="ks-fig-frame">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={cropUrl}
          alt={altText}
          className={compact ? "ks-fig-img is-compact" : "ks-fig-img"}
          data-testid="ks-figure-crop-img"
          loading={shouldLoadEager ? "eager" : "lazy"}
          onError={() => setFailedUrl(cropUrl)}
        />
        {!compact && (figureCrop.figureLabel || figureCrop.caption) ? (
          <figcaption className="ks-fig-caption">
            {figureCaption(figureCrop)}
          </figcaption>
        ) : null}
      </figure>
    );
  }

  if (figureCrop.caption || figureCrop.figureLabel) {
    return (
      <div className="ks-fig-caption" data-testid="ks-figure-crop-fallback">
        {figureCaption(figureCrop)}
      </div>
    );
  }

  return null;
}
