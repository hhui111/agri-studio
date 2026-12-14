import React from 'react';
import { AbsoluteFill, Img, interpolate, useCurrentFrame, staticFile } from 'remotion';

/**
 * 路径 C · 找地需求专属封面 (CoverDemand)
 * 一眼看懂：求租 → 面积（黄色大字）→ 用途 → 地区 → 硬条件 → 行动号召。
 * 不放期号、来源、印章，不放任何联系方式。
 */

export type CoverDemandProps = {
  tag: string;        // 顶部黄色胶囊 "找地 · 客户需求"
  method: string;     // "求租"
  area: string;       // 面积原文 "200亩以上"
  usage: string;      // 短用途 "高山蔬菜地"
  region: string;     // 地区 "川西江油—大邑一带"
  condition: string;  // 一行条件 "要求：海拔1200~3000米"
  cta: string;        // 红色行动条
  footer: string;     // "芋灵辉 · 找地对接"
  bgPath?: string;
  bgEnabled: boolean;
};

export const DEFAULT_COVER_DEMAND_PROPS: CoverDemandProps = {
  tag: '找地 · 客户需求',
  method: '求租',
  area: '200亩以上',
  usage: '高山蔬菜地',
  region: '川西江油—大邑一带',
  condition: '要求：海拔1200~3000米',
  cta: '有地的业主 · 评论区留地区和面积',
  footer: '芋灵辉 · 找地对接',
  bgPath: undefined,
  bgEnabled: false,
};

// 半角字符按 0.6 个字宽估算，让字号随字数自适应，不溢出
const units = (s: string) => Array.from(s || '').reduce((n, ch) => n + (/[\x00-\xff]/.test(ch) ? 0.6 : 1), 0);
const fit = (s: string, base: number, maxW: number, min: number) =>
  Math.max(min, Math.min(base, Math.floor(maxW / Math.max(units(s), 1))));

export const CoverDemand: React.FC<CoverDemandProps> = (p) => {
  const frame = useCurrentFrame();
  const hold = 24;
  const a = Math.max(frame - hold, 0);
  const pulse = frame < hold ? 1 : interpolate(a, [0, 20], [1, 1.04], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const hasBg = p.bgEnabled && p.bgPath;
  const W = 860;

  const line = (top: number, text: string, size: number, color: string, weight = 900, extra: React.CSSProperties = {}) =>
    text ? (
      <div style={{ position: 'absolute', top, left: 0, width: '100%', textAlign: 'center' }}>
        <span style={{
          color, fontSize: size, fontWeight: weight, lineHeight: 1.1, letterSpacing: 2,
          textShadow: '0 4px 14px rgba(0,0,0,0.75), 0 2px 3px rgba(0,0,0,0.6)', whiteSpace: 'nowrap', ...extra,
        }}>{text}</span>
      </div>
    ) : null;

  return (
    <AbsoluteFill style={{
      background: 'linear-gradient(180deg, #0b1410 0%, #16241b 45%, #0b1410 100%)',
      fontFamily: '"PingFang SC","Hiragino Sans GB",sans-serif',
    }}>
      {hasBg && (
        <>
          <Img src={staticFile(p.bgPath as string)} style={{
            position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', filter: 'blur(3px)',
          }} />
          <div style={{ position: 'absolute', inset: 0, background: 'rgba(0,0,0,0.48)' }} />
        </>
      )}

      {/* 顶部黄色胶囊 */}
      <div style={{ position: 'absolute', top: 300, left: 0, width: '100%', textAlign: 'center' }}>
        <span style={{
          display: 'inline-block', padding: '16px 48px', background: '#facc15', color: '#0f172a',
          fontSize: 54, fontWeight: 900, letterSpacing: 6, borderRadius: 26,
          boxShadow: '0 8px 22px rgba(0,0,0,0.45)',
        }}>{p.tag}</span>
      </div>

      {line(440, p.method, fit(p.method, 210, W, 120), '#ffffff')}
      {line(700, p.area, fit(p.area, 160, W, 90), '#facc15', 900, { display: 'inline-block', transform: `scale(${pulse})` })}
      {line(905, p.usage, fit(p.usage, 120, W, 72), '#ffffff')}
      {line(1072, p.region, fit(p.region, 64, W, 40), '#e2e8f0', 700)}
      {line(1162, p.condition, fit(p.condition, 50, W, 34), '#cbd5e1', 700)}

      {/* 红色行动条 */}
      {p.cta ? (
        <div style={{ position: 'absolute', top: 1290, left: 0, width: '100%', textAlign: 'center' }}>
          <span style={{
            display: 'inline-block', padding: '20px 44px', background: '#dc2626', color: '#ffffff',
            fontSize: fit(p.cta, 52, 900, 36), fontWeight: 900, letterSpacing: 2, borderRadius: 20,
            boxShadow: '0 10px 26px rgba(220,38,38,0.45)', whiteSpace: 'nowrap',
          }}>{p.cta}</span>
        </div>
      ) : null}

      {line(1440, p.footer, 38, '#94a3b8', 700)}
    </AbsoluteFill>
  );
};
