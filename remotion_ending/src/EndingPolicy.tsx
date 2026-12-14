import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
  staticFile,
} from 'remotion';
import { SAFE } from './Cover';

export type EndingPolicyProps = {
  title: string;
  subtitle: string;
  guide: string;
  tagText: string;
  hookText: string;
  themeMain: string;       // 深蓝主色 (#0d2b4e)
  themeMainDark: string;   // 深蓝暗色 (#061a30)
  themeAccent: string;     // 金色强调 (#d4a24c)
  themeHighlight: string;  // 高亮红印 (#c62828)
  titleColor: string;
  subtitleColor: string;
  guideColor: string;
  titleSize: number;
  subtitleSize: number;
  guideSize: number;
  titleBold: boolean;
  subtitleBold?: boolean;
  guideBold: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  audioEnabled: boolean;
  audioPath?: string;
  audioVolume: number;
  audioPlaybackRate: number;
  durationFrames: number;
  showSafeGuide: boolean;
};

export const DEFAULT_ENDING_POLICY_PROPS: EndingPolicyProps = {
  title: '芋灵辉 · 懂政策更懂农业',
  subtitle: '—— 政策算清 · 投资不踩雷 ——',
  guide: '✦ 关注防坑 · 科学种粮 ✦',
  tagText: '干货分享 · 权威解读',
  hookText: '👇 评论区回复【资料】· 领补贴测算表',
  themeMain: '#0d2b4e',
  themeMainDark: '#061a30',
  themeAccent: '#d4a24c',
  themeHighlight: '#c62828',
  titleColor: '#ffffff',
  subtitleColor: '#e0c080',
  guideColor: '#d4a24c',
  titleSize: 60,
  subtitleSize: 36,
  guideSize: 46,
  titleBold: true,
  subtitleBold: false,
  guideBold: true,
  logoPath: undefined,
  logoEnabled: true,
  audioEnabled: true,
  audioPath: 'ending_audio.wav',
  audioVolume: 1.0,
  audioPlaybackRate: 1.0,
  durationFrames: 90,
  showSafeGuide: false,
};

/**
 * 政策解读 / AI 知识干货专属片尾（EndingPolicy）
 * 视觉基调：深蓝官方底 + 烫金细双边框 + 权威金色双环 + 知识型私域转化钩子
 * 与政策解读封面（CoverPolicy）100% 视觉与品牌心智呼应
 * 严格遵守抖音+视频号双平台安全区与站外导流风控铁律
 */
export const EndingPolicy: React.FC<EndingPolicyProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timelineFrame = frame * (90 / Math.max(1, props.durationFrames - 1));

  // Logo 弹入 (0-25f)
  const logoScale = spring({
    frame: timelineFrame,
    fps,
    config: { damping: 12, stiffness: 120, mass: 0.6 },
  });

  // 金色双环脉动 (围绕 logo)
  const ringPulse1 = interpolate(
    timelineFrame % 60,
    [0, 30, 60],
    [1, 1.08, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );
  const ringPulse2 = interpolate(
    timelineFrame % 60,
    [0, 30, 60],
    [1, 1.15, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // 文字渐入与上浮
  const titleOpacity = interpolate(timelineFrame, [8, 26], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const titleY = interpolate(timelineFrame, [8, 26], [35, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const subOpacity = interpolate(timelineFrame, [18, 36], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const subY = interpolate(timelineFrame, [18, 36], [20, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const guideOpacity = interpolate(timelineFrame, [28, 46], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const guideScale = interpolate(
    timelineFrame % 50,
    [0, 25, 50],
    [1, 1.05, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // 顶部/底部金色饰条弹入
  const barWidth = interpolate(timelineFrame, [4, 24], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // 金色光晕扫过 (40-90f)
  const shineX = interpolate(timelineFrame, [40, 90], [-300, 1380], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const shineOpacity = interpolate(
    timelineFrame,
    [40, 65, 90],
    [0, 0.35, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // 深蓝官方纹理渐变
  const blueOfficialBg: React.CSSProperties = {
    background: `
      radial-gradient(circle at 50% 30%, ${props.themeMain} 0%, ${props.themeMainDark} 75%, #030d1a 100%)
    `,
  };

  return (
    <AbsoluteFill
      style={{
        ...blueOfficialBg,
        fontFamily:
          '"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Songti SC","STSong","Noto Sans CJK SC",serif',
        overflow: 'hidden',
      }}
    >
      {/* 品牌音效 */}
      {props.audioEnabled && props.audioPath && (
        <Audio
          src={staticFile(props.audioPath)}
          volume={props.audioVolume}
          playbackRate={props.audioPlaybackRate}
        />
      )}

      {/* 顶部/底部烫金条 */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: `${barWidth}%`, height: 6, background: props.themeAccent }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 6, right: 0, width: `${barWidth}%`, height: 6, background: props.themeAccent }} />

      {/* 内圈烫金双细框（公文规范框） */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `2px solid ${props.themeAccent}88`,
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 36, left: 212, right: 212,
        bottom: 1920 - SAFE.safeBottom + 36,
        border: `1px solid ${props.themeAccent}44`,
        pointerEvents: 'none',
      }} />

      {/* 金色光晕扫过 */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: shineX,
          width: 260,
          height: '100%',
          background:
            'linear-gradient(90deg, transparent, rgba(212,162,76,0.3), transparent)',
          opacity: shineOpacity,
          filter: 'blur(24px)',
          pointerEvents: 'none',
          transform: 'skewX(-15deg)',
        }}
      />

      {/* 顶部横幅胶囊（政策干货标签） */}
      <div style={{
        position: 'absolute', top: 340, left: 0, width: '100%',
        textAlign: 'center',
      }}>
        <span style={{
          display: 'inline-block',
          padding: '12px 48px',
          fontSize: 34,
          color: '#ffffff',
          fontWeight: 800,
          letterSpacing: 8,
          background: `linear-gradient(135deg, ${props.themeHighlight}, #9e1c1c)`,
          border: `2px solid ${props.themeAccent}`,
          borderRadius: 999,
          boxShadow: '0 6px 20px rgba(0,0,0,0.5)',
        }}>
          {props.tagText}
        </span>
      </div>

      {/* 金色双环脉动（围绕 Logo） */}
      <div
        style={{
          position: 'absolute',
          left: 540 - 170,
          top: 620 - 170,
          width: 340,
          height: 340,
          border: `2px solid ${props.themeAccent}30`,
          borderRadius: '50%',
          transform: `scale(${ringPulse2})`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 540 - 150,
          top: 620 - 150,
          width: 300,
          height: 300,
          border: `5px solid ${props.themeAccent}70`,
          borderRadius: '50%',
          transform: `scale(${ringPulse1})`,
        }}
      />

      {/* Logo 弹入 */}
      {props.logoEnabled && (
        <div
          style={{
            position: 'absolute',
            left: 540 - 100,
            top: 620 - 100,
            width: 200,
            height: 200,
            transform: `scale(${logoScale})`,
            transformOrigin: 'center',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            borderRadius: '50%',
            overflow: 'hidden',
            background: '#ffffff',
            boxShadow: `0 10px 40px rgba(0,0,0,0.6), 0 0 0 4px ${props.themeAccent}, 0 0 0 8px ${props.themeHighlight}`,
          }}
        >
          <Img
            src={staticFile(props.logoPath || 'policy_logo.png')}
            style={{ width: '90%', height: '90%', objectFit: 'contain' }}
          />
        </div>
      )}

      {/* 主标题（白字金色光晕，政策官方定位 · 严格 nowrap 防孤字掉行） */}
      <div
        style={{
          position: 'absolute',
          top: 890 - (props.titleSize || 60) / 2,
          left: 0,
          width: '100%',
          textAlign: 'center',
          boxSizing: 'border-box',
          whiteSpace: 'nowrap',
          fontSize: props.titleSize || 60,
          color: props.titleColor,
          fontWeight: props.titleBold ? 900 : 600,
          letterSpacing: 4,
          opacity: titleOpacity,
          transform: `translateY(${titleY}px)`,
          textShadow: `0 2px 10px rgba(0,0,0,0.8), 0 0 20px ${props.themeAccent}50`,
        }}
      >
        {props.title}
      </div>

      {/* 副标题（金色标语，居中对齐） */}
      <div
        style={{
          position: 'absolute',
          top: 1020,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: subOpacity,
          transform: `translateY(${subY}px)`,
        }}
      >
        <span style={{
          fontSize: props.subtitleSize,
          color: props.subtitleColor,
          fontWeight: props.subtitleBold ? 900 : 500,
          letterSpacing: 4,
          textShadow: '0 2px 8px rgba(0,0,0,0.7)',
        }}>
          {props.subtitle}
        </span>
      </div>

      {/* 引导语（金色渐变胶囊 CTA） */}
      <div
        style={{
          position: 'absolute',
          top: 1150,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: guideOpacity,
          transform: `scale(${guideScale})`,
          transformOrigin: 'center',
        }}
      >
        <span style={{
          display: 'inline-block',
          padding: '16px 52px',
          fontSize: props.guideSize,
          color: '#1a1005',
          fontWeight: 900,
          letterSpacing: 6,
          background: `linear-gradient(135deg, #f5c96a, ${props.themeAccent}, #c6922e)`,
          border: `2px solid #ffffff`,
          borderRadius: 999,
          boxShadow: `0 8px 30px rgba(0,0,0,0.5), 0 0 25px ${props.themeAccent}60`,
        }}>
          {props.guide}
        </span>
      </div>

      {/* 底部行动号召（政策知识专属轻转化钩子 · 严格杜绝站外敏感词） */}
      <div style={{
        position: 'absolute',
        top: 1280,
        left: 0,
        width: '100%',
        textAlign: 'center',
        opacity: subOpacity,
      }}>
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 12,
          padding: '10px 32px',
          background: 'rgba(6, 26, 48, 0.85)',
          border: `2px solid ${props.themeAccent}`,
          borderRadius: 999,
          fontSize: 30,
          color: '#ffffff',
          fontWeight: 800,
          letterSpacing: 2,
          boxShadow: '0 6px 16px rgba(0,0,0,0.6)',
        }}>
          <span>{props.hookText}</span>
        </div>
      </div>

      {/* 安全区可视化 */}
      {props.showSafeGuide && (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: SAFE.topGuard, background: 'rgba(255,0,0,0.15)', border: '2px dashed #ff3333', pointerEvents: 'none' }} />
          <div style={{ position: 'absolute', top: SAFE.safeBottom, left: 0, right: 0, bottom: 0, background: 'rgba(255,0,0,0.18)', border: '2px dashed #ff3333', pointerEvents: 'none' }} />
        </>
      )}
    </AbsoluteFill>
  );
};
