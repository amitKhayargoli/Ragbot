export const bridgeProtocolVersion = 1 as const;

export type BridgeProtocolPlaceholder = {
  version: typeof bridgeProtocolVersion;
};
