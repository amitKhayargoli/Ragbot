export type WebSdkConfig = {
  deploymentId: string;
  apiUrl: string;
};

export function configure(config: WebSdkConfig): WebSdkConfig {
  return config;
}
