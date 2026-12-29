/**
 * 60 秒莱茵生命双语宣传片骨架合成（6 幕 × 60fps = 3600 帧，严格基于 useCurrentFrame/spring）。
 */

import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { PROMO_COPY, type PromoLang } from "./i18n";
import { RHINE_THEME, VIDEO_SPEC } from "./theme";

export interface PromoVideoProps {
  lang?: PromoLang;
}

const GridBackdrop: React.FC<{ light?: boolean }> = ({ light = false }) => {
  const palette = light ? RHINE_THEME.light : RHINE_THEME.dark;
  const frame = useCurrentFrame();
  const scanY = interpolate(frame % 240, [0, 240], [-40, 1120]);
  return (
    <AbsoluteFill
      style={{
        backgroundColor: palette.bg,
        backgroundImage: `linear-gradient(to right, ${palette.gridLine} 1px, transparent 1px), linear-gradient(to bottom, ${palette.gridLine} 1px, transparent 1px)`,
        backgroundSize: "32px 32px",
        color: palette.textPrimary,
        fontFamily: RHINE_THEME.fontSans,
      }}
    >
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: scanY,
          height: 2,
          backgroundColor: palette.accent,
          opacity: 0.25,
        }}
      />
    </AbsoluteFill>
  );
};

const SceneCard: React.FC<{
  badge: string;
  headline: string;
  subtitle: string;
  light?: boolean;
  extra?: React.ReactNode;
}> = ({ badge, headline, subtitle, light = false, extra }) => {
  const palette = light ? RHINE_THEME.light : RHINE_THEME.dark;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const reveal = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const translateY = interpolate(reveal, [0, 1], [32, 0]);
  return (
    <AbsoluteFill>
      <GridBackdrop light={light} />
      <AbsoluteFill
        style={{
          justifyContent: "center",
          alignItems: "center",
          padding: 96,
          opacity: reveal,
          transform: `translateY(${translateY}px)`,
        }}
      >
        <div
          style={{
            fontFamily: RHINE_THEME.fontMono,
            fontSize: 22,
            letterSpacing: "0.14em",
            color: palette.accent,
            border: `1px solid ${palette.accent}`,
            padding: "8px 18px",
            borderRadius: 2,
            marginBottom: 28,
          }}
        >
          {badge}
        </div>
        <h1 style={{ fontSize: 72, fontWeight: 700, margin: 0, textAlign: "center", maxWidth: 1400 }}>
          {headline}
        </h1>
        <p
          style={{
            fontSize: 32,
            color: palette.textSecondary,
            marginTop: 24,
            textAlign: "center",
            maxWidth: 1280,
          }}
        >
          {subtitle}
        </p>
        {extra}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const PromoVideo: React.FC<PromoVideoProps> = ({ lang = "zh" }) => {
  const copy = PROMO_COPY[lang] ?? PROMO_COPY.zh;
  const { scenes } = VIDEO_SPEC;
  return (
    <AbsoluteFill>
      <Sequence from={scenes.intro.from} durationInFrames={scenes.intro.duration}>
        <SceneCard {...copy.scenes.intro} />
      </Sequence>
      <Sequence from={scenes.setup.from} durationInFrames={scenes.setup.duration}>
        <SceneCard
          {...copy.scenes.setup}
          extra={
            <div style={{ display: "flex", gap: 28, marginTop: 48 }}>
              {copy.scenes.setup.metrics.map((metric) => (
                <div
                  key={metric}
                  style={{
                    border: `1px solid ${RHINE_THEME.dark.border}`,
                    backgroundColor: RHINE_THEME.dark.surface,
                    padding: "20px 36px",
                    fontSize: 26,
                    fontFamily: RHINE_THEME.fontMono,
                    borderRadius: 2,
                  }}
                >
                  {metric}
                </div>
              ))}
            </div>
          }
        />
      </Sequence>
      <Sequence from={scenes.manufacturing.from} durationInFrames={scenes.manufacturing.duration}>
        <SceneCard {...copy.scenes.manufacturing} />
      </Sequence>
      <Sequence from={scenes.market.from} durationInFrames={scenes.market.duration}>
        <SceneCard {...copy.scenes.market} />
      </Sequence>
      <Sequence from={scenes.themes.from} durationInFrames={scenes.themes.duration}>
        <SceneCard {...copy.scenes.themes} light />
      </Sequence>
      <Sequence from={scenes.outro.from} durationInFrames={scenes.outro.duration}>
        <SceneCard
          {...copy.scenes.outro}
          extra={
            <div style={{ marginTop: 40, textAlign: "center", fontFamily: RHINE_THEME.fontMono }}>
              <div style={{ fontSize: 28, color: RHINE_THEME.dark.accent }}>{copy.scenes.outro.cta}</div>
              <div style={{ fontSize: 22, color: RHINE_THEME.dark.textSecondary, marginTop: 12 }}>
                {copy.licenseBadge} · {copy.repoUrl}
              </div>
            </div>
          }
        />
      </Sequence>
    </AbsoluteFill>
  );
};
