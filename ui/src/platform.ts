/** The OS the window runs on: shortcuts and OS-specific hints depend on it. */
export const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
export const IS_WINDOWS = /Win/.test(navigator.platform);
