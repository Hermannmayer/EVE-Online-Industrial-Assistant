import React from "react";
import { Composition } from "remotion";
import { PromoVideo } from "./PromoVideo";
import { VIDEO_SPEC } from "./theme";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="PromoVideo"
      component={PromoVideo}
      durationInFrames={VIDEO_SPEC.durationInFrames}
      fps={VIDEO_SPEC.fps}
      width={VIDEO_SPEC.width}
      height={VIDEO_SPEC.height}
      defaultProps={{ lang: "zh" }}
    />
  );
};
