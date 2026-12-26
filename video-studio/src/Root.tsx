import React from "react";
import { Composition } from "remotion";
import { DeckVideo, DeckVideoProps, DEFAULT_DECK_PROPS } from "./DeckVideo";

const FPS = 30;

const calcFrames = (props: DeckVideoProps): number => {
  const slides = props.slides && props.slides.length > 0 ? props.slides : (DEFAULT_DECK_PROPS.slides ?? []);
  const totalSec = slides.reduce((acc, s) => acc + (s.durationSec ?? 3.5), 0);
  return Math.max(FPS * 3, Math.round(totalSec * FPS));
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="XhsDeck34"
        component={DeckVideo}
        durationInFrames={calcFrames(DEFAULT_DECK_PROPS)}
        fps={FPS}
        width={1080}
        height={1440}
        defaultProps={DEFAULT_DECK_PROPS}
        calculateMetadata={({ props }) => ({
          durationInFrames: calcFrames(props),
        })}
      />
      <Composition
        id="XhsDeck916"
        component={DeckVideo}
        durationInFrames={calcFrames(DEFAULT_DECK_PROPS)}
        fps={FPS}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_DECK_PROPS}
        calculateMetadata={({ props }) => ({
          durationInFrames: calcFrames(props),
        })}
      />
      <Composition
        id="Landscape169"
        component={DeckVideo}
        durationInFrames={calcFrames(DEFAULT_DECK_PROPS)}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={DEFAULT_DECK_PROPS}
        calculateMetadata={({ props }) => ({
          durationInFrames: calcFrames(props),
        })}
      />
    </>
  );
};
