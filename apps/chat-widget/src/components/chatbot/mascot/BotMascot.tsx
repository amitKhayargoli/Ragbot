import { useEffect, useRef, useState } from 'preact/hooks';
import lightSpriteUrl from '../assets/bot-sprites-light.webp';
import lightIdleUrl from '../assets/bot-idle-light.webp';
import thinkingSpriteUrl from '../assets/bot-thinking-6.webp';
import completionDarkSpriteUrl from '../assets/bot-thinking-complete-dark.webp';
import completionLightSpriteUrl from '../assets/bot-thinking-complete-light.webp';
import type { ResolvedWidgetTheme } from '../theme';
import {
  BOT_FRAME_COUNT,
  getAnimationDuration,
  getMascotSprite,
  type BotState,
} from './animations';
import { resolveAssetStatus, type MascotAssetStatus } from './mascotAssets';
import { useBotAnimation } from './useBotAnimation';
import './BotMascot.css';

type MascotCrop = 'square' | 'portrait';

type BotMascotProps = {
  state?: BotState;
  size?: number;
  active?: boolean;
  className?: string;
  crop?: MascotCrop;
  theme?: ResolvedWidgetTheme;
};

const assetUrls = {
  light: {
    default: lightSpriteUrl,
    thinking: thinkingSpriteUrl,
    completion: completionLightSpriteUrl,
    idle: lightIdleUrl,
  },
  dark: {
    default: lightSpriteUrl,
    thinking: thinkingSpriteUrl,
    completion: completionDarkSpriteUrl,
    idle: lightIdleUrl,
  },
} satisfies Record<ResolvedWidgetTheme, Record<'default' | 'thinking' | 'completion' | 'idle', string>>;

const assetPromises: Partial<Record<ResolvedWidgetTheme, Promise<MascotAssetStatus>>> = {};

function canLoad(url: string): Promise<boolean> {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(true);
    image.onerror = () => resolve(false);
    image.src = url;
  });
}

function preloadAssets(theme: ResolvedWidgetTheme): Promise<MascotAssetStatus> {
  assetPromises[theme] ??= Promise.resolve().then(async () => {
    const urls = assetUrls[theme];
    const forcedFailure = import.meta.env.DEV
      ? new URLSearchParams(window.location.search).get('asset-failure')
      : null;
    const spriteLoaded = forcedFailure === 'sprite' || forcedFailure === 'all'
      ? false
      : (await Promise.all([
        canLoad(urls.default),
        canLoad(urls.thinking),
        canLoad(urls.completion),
      ])).every(Boolean);
    const fallbackLoaded = forcedFailure === 'all' ? false : await canLoad(urls.idle);
    return resolveAssetStatus(spriteLoaded, fallbackLoaded);
  });
  return assetPromises[theme]!;
}

export function BotMascot({
  state = 'idle',
  size = 160,
  active = true,
  className = '',
  crop = 'square',
  theme = 'light',
}: BotMascotProps) {
  const rootRef = useRef<HTMLSpanElement>(null);
  const [assetState, setAssetState] = useState<{ theme: ResolvedWidgetTheme; status: MascotAssetStatus }>({
    theme,
    status: 'loading',
  });
  const assetStatus = assetState.theme === theme ? assetState.status : 'loading';
  const urls = assetUrls[theme];
  const [documentVisible, setDocumentVisible] = useState(!document.hidden);
  const [inViewport, setInViewport] = useState(true);
  const animationEnabled = active && documentVisible && inViewport && assetStatus === 'sprite';
  const frame = useBotAnimation(state, animationEnabled);

  useEffect(() => {
    let mounted = true;
    void preloadAssets(theme).then((status) => {
      if (mounted) setAssetState({ theme, status });
    });
    return () => {
      mounted = false;
    };
  }, [theme]);

  useEffect(() => {
    const sync = () => setDocumentVisible(!document.hidden);
    document.addEventListener('visibilitychange', sync);
    return () => document.removeEventListener('visibilitychange', sync);
  }, []);

  useEffect(() => {
    const element = rootRef.current;
    if (!element || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(([entry]) => setInViewport(entry.isIntersecting), {
      threshold: 0.05,
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const isPortrait = crop === 'portrait';
  const style = {
    '--cbm-width': `${size}px`,
    '--cbm-ratio': isPortrait ? '414 / 623' : '1 / 1',
    '--cbm-reaction-duration': `${getAnimationDuration(state)}ms`,
  };
  const position = `${(frame / (BOT_FRAME_COUNT - 1)) * 100}% center`;
  const sprite = getMascotSprite(state);
  const spriteUrl = urls[sprite];
  const paused = !active || !documentVisible || !inViewport;

  return (
    <span
      ref={rootRef}
      aria-hidden="true"
      className={`cbm-root cbm-root--${crop} cbm-root--${theme} ${className}`.trim()}
      data-asset={assetStatus}
      data-sheet={sprite}
      data-theme={theme}
      style={style}
    >
      <span className="cbm-motion" data-state={state} data-paused={paused}>
        <span
          className="cbm-reaction"
          data-state={state}
          data-reacting={state === 'greeting' || state === 'success' || state === 'responding'}
        >
          {assetStatus === 'failed' ? (
            <span className="cbm-fallback-icon">✦</span>
          ) : (
            <span
              className="cbm-art"
              style={{
                backgroundImage: `url("${assetStatus === 'sprite' ? spriteUrl : urls.idle}")`,
                backgroundPosition: assetStatus === 'sprite' ? position : 'center',
                backgroundSize: assetStatus === 'sprite' ? '600% 100%' : '100% 100%',
              }}
            />
          )}
        </span>
      </span>
    </span>
  );
}
