type ComposerKeyEvent = Pick<KeyboardEvent, 'key' | 'shiftKey' | 'isComposing'>;

export function shouldSendMessage(event: ComposerKeyEvent): boolean {
  return event.key === 'Enter' && !event.shiftKey && !event.isComposing;
}
