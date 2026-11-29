export type MascotAssetStatus = 'loading' | 'sprite' | 'fallback' | 'failed';

export function resolveAssetStatus(spriteLoaded: boolean, fallbackLoaded: boolean): MascotAssetStatus {
  if (spriteLoaded) return 'sprite';
  return fallbackLoaded ? 'fallback' : 'failed';
}
