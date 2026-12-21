import { alpha, createTheme, type PaletteMode } from '@mui/material';

// The world is a reference desk: graphite paper, ink, one stamped accent.
// Violet is the brand accent and leaves every surface to do its job in one place.
export const brand = {
  accent: '#6c55b5',
  accentHover: '#5b459f',
  accentDark: '#9b86e6',
  accentDarkHover: '#ac9aee',
  success: '#15803d',
  successDark: '#4cc38a',
  danger: '#b42318',
  dangerDark: '#e5484d',
  warning: '#92500e',
  warningDark: '#d9a441',
};

type Ramp = {
  canvas: string;
  panel: string;
  raised: string;
  sunken: string;
  text: string;
  secondary: string;
  muted: string;
  hairline: string;
  hairlineStrong: string;
};

const light: Ramp = {
  canvas: '#f6f6f7',
  panel: '#ffffff',
  raised: '#efeff1',
  sunken: '#fafafb',
  text: '#17181b',
  secondary: '#55575f',
  muted: '#797b84',
  hairline: 'rgba(23, 24, 27, 0.10)',
  hairlineStrong: 'rgba(23, 24, 27, 0.18)',
};

const dark: Ramp = {
  canvas: '#101114',
  panel: '#17181c',
  raised: '#22242a',
  sunken: '#0c0d0f',
  text: '#eceef2',
  secondary: '#a3a6ae',
  muted: '#7e828b',
  hairline: 'rgba(236, 238, 242, 0.10)',
  hairlineStrong: 'rgba(236, 238, 242, 0.18)',
};

export const fontPrimary = '"Geist Variable", "Geist", ui-sans-serif, system-ui, sans-serif';
export const fontSecondary = '"Inter Variable", Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

const ease = 'cubic-bezier(0.22, 1, 0.36, 1)';

export function createRagbotTheme(mode: PaletteMode) {
  const isDark = mode === 'dark';
  const ramp = isDark ? dark : light;
  const accent = isDark ? brand.accentDark : brand.accent;
  const accentHover = isDark ? brand.accentDarkHover : brand.accentHover;

  return createTheme({
    palette: {
      mode,
      primary: {
        main: accent,
        light: isDark ? brand.accentDarkHover : brand.accent,
        dark: accentHover,
        contrastText: isDark ? '#17181b' : '#ffffff',
      },
      secondary: { main: ramp.secondary, contrastText: ramp.panel },
      info: { main: ramp.secondary },
      success: { main: isDark ? brand.successDark : brand.success },
      error: { main: isDark ? brand.dangerDark : brand.danger },
      warning: { main: isDark ? brand.warningDark : brand.warning },
      background: { default: ramp.canvas, paper: ramp.panel },
      text: { primary: ramp.text, secondary: ramp.secondary, disabled: ramp.muted },
      divider: ramp.hairline,
      action: {
        hover: isDark ? 'rgba(236, 238, 242, 0.06)' : 'rgba(23, 24, 27, 0.04)',
        selected: isDark ? 'rgba(236, 238, 242, 0.09)' : 'rgba(23, 24, 27, 0.06)',
        focus: alpha(accent, isDark ? 0.35 : 0.28),
      },
    },
    shape: { borderRadius: 12 },
    transitions: {
      easing: {
        // Spring-ish overshoot so menus, dialogs and the drawer settle instead of stopping dead.
        easeInOut: 'cubic-bezier(0.34, 1.3, 0.64, 1)',
        easeOut: 'cubic-bezier(0.34, 1.4, 0.64, 1)',
        easeIn: 'cubic-bezier(0.55, 0, 1, 0.45)',
        sharp: 'cubic-bezier(0.34, 1.4, 0.64, 1)',
      },
      duration: {
        shortest: 390,
        shorter: 480,
        short: 570,
        standard: 690,
        complex: 840,
        enteringScreen: 750,
        leavingScreen: 480,
      },
    },
    typography: {
      fontFamily: fontSecondary,
      htmlFontSize: 16,
      fontSize: 13,
      h4: { fontFamily: fontPrimary, fontSize: '28px', lineHeight: 1.35, fontWeight: 600, letterSpacing: '-0.035em' },
      h5: { fontFamily: fontPrimary, fontSize: '20px', lineHeight: 1.35, fontWeight: 600, letterSpacing: '-0.025em', fontVariantNumeric: 'tabular-nums' },
      h6: { fontFamily: fontPrimary, fontSize: '16px', lineHeight: 1.35, fontWeight: 600, letterSpacing: '-0.02em' },
      subtitle1: { fontFamily: fontSecondary, fontSize: '14px', lineHeight: 1.6, fontWeight: 500 },
      subtitle2: { fontFamily: fontSecondary, fontSize: '13px', lineHeight: 1.5, fontWeight: 500, letterSpacing: 0 },
      body1: { fontFamily: fontSecondary, fontSize: '14px', lineHeight: 1.6, fontWeight: 400 },
      body2: { fontFamily: fontSecondary, fontSize: '13px', lineHeight: 1.6, fontWeight: 400 },
      caption: { fontFamily: fontSecondary, fontSize: '12px', lineHeight: 1.5, fontWeight: 400, letterSpacing: 0 },
      button: { fontFamily: fontSecondary, fontSize: '13px', lineHeight: 1.4, fontWeight: 500, textTransform: 'none', letterSpacing: 0 },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          ':root': {
            '--font-primary': fontPrimary,
            '--font-secondary': fontSecondary,
            '--font-size-xs': '11px',
            '--font-size-sm': '12px',
            '--font-size-base': '13px',
            '--font-size-md': '14px',
            '--font-size-lg': '16px',
            '--font-size-xl': '20px',
            '--font-size-2xl': '28px',
            '--font-size-metric': '32px',
            '--tracking-tight': '-0.035em',
            '--tracking-heading': '-0.025em',
            '--tracking-normal': '0',
            '--leading-tight': '1.2',
            '--leading-heading': '1.35',
            '--leading-body': '1.6',
            '--ease': ease,
            '--ease-out': 'cubic-bezier(0.23, 1, 0.32, 1)',
            '--ease-in-out': 'cubic-bezier(0.77, 0, 0.175, 1)',
            '--ease-drawer': 'cubic-bezier(0.32, 0.72, 0, 1)',
            // Real damped-spring curves are installed by styles.css via @supports (linear()); these are the fallbacks.
            '--ease-spring': 'cubic-bezier(0.34, 1.56, 0.64, 1)',
            '--ease-spring-soft': 'cubic-bezier(0.34, 1.3, 0.64, 1)',
            '--ease-spring-hover': 'cubic-bezier(0.34, 1.24, 0.64, 1)',
            '--duration-press': '500ms',
            '--duration-release': '1000ms',
            '--duration-hover': '480ms',
            '--duration-enter': '720ms',
            '--accent': accent,
            '--accent-hover': accentHover,
            '--accent-soft': alpha(accent, isDark ? 0.16 : 0.09),
            // MUI only emits --mui-palette-* when its CSS-vars provider is used, so plain CSS needs its own names.
            '--canvas': ramp.canvas,
            '--panel': ramp.panel,
            '--ink': ramp.text,
            '--ink-secondary': ramp.secondary,
            '--ink-muted': ramp.muted,
            '--ok': isDark ? brand.successDark : brand.success,
            '--bad': isDark ? brand.dangerDark : brand.danger,
            '--warn': isDark ? brand.warningDark : brand.warning,
            '--hairline': ramp.hairline,
            '--hairline-strong': ramp.hairlineStrong,
            '--surface-raised': ramp.raised,
            '--surface-sunken': ramp.sunken,
          },
          '*:focus-visible': {
            outline: `2px solid ${alpha(accent, isDark ? 0.75 : 0.6)}`,
            outlineOffset: 2,
          },
        },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: {
            minHeight: 38,
            paddingInline: 16,
            borderRadius: 8,
            fontSize: '13px',
            boxShadow: 'none',
            transition: `transform var(--duration-release) var(--ease-spring), background-color var(--duration-hover) var(--ease-spring-hover), border-color var(--duration-hover) var(--ease-spring-hover), color var(--duration-hover) var(--ease-spring-hover)`,
            '&:active': {
              transform: 'scale(0.97)',
              transition: `transform var(--duration-press) var(--ease-spring-soft), background-color var(--duration-hover) var(--ease-spring-hover), border-color var(--duration-hover) var(--ease-spring-hover), color var(--duration-hover) var(--ease-spring-hover)`,
            },
          },
          sizeSmall: { minHeight: 32, paddingInline: 12 },
          containedPrimary: {
            backgroundColor: accent,
            color: isDark ? '#17181b' : '#ffffff',
            '&:hover': { backgroundColor: accentHover },
          },
          outlined: {
            borderColor: ramp.hairlineStrong,
            color: ramp.text,
            '&:hover': { borderColor: ramp.text, backgroundColor: 'transparent' },
          },
          text: {
            color: ramp.secondary,
            '&:hover': { color: ramp.text, backgroundColor: 'transparent' },
          },
        },
      },
      MuiIconButton: {
        styleOverrides: {
          root: {
            color: ramp.muted,
            borderRadius: 8,
            transition: `transform var(--duration-release) var(--ease-spring), color var(--duration-hover) var(--ease-spring-hover), background-color var(--duration-hover) var(--ease-spring-hover)`,
            '&:hover': { color: ramp.text, backgroundColor: ramp.raised },
            '&:active': {
              transform: 'scale(0.94)',
              transition: `transform var(--duration-press) var(--ease-spring-soft), color var(--duration-hover) var(--ease-spring-hover), background-color var(--duration-hover) var(--ease-spring-hover)`,
            },
          },
        },
      },
      MuiListItemButton: {
        styleOverrides: {
          root: {
            borderRadius: 8,
            color: ramp.secondary,
            transition: `background-color var(--duration-hover) var(--ease-spring-hover), color var(--duration-hover) var(--ease-spring-hover)`,
            '&:hover': { backgroundColor: ramp.raised, color: ramp.text },
            '&.Mui-selected, &.Mui-selected:hover': {
              backgroundColor: ramp.raised,
              color: ramp.text,
              boxShadow: `inset 0 0 0 1px ${ramp.hairline}`,
            },
          },
        },
      },
      MuiChip: {
        styleOverrides: {
          root: {
            height: 22,
            borderRadius: 6,
            fontFamily: fontSecondary,
            fontSize: '12px',
            fontWeight: 500,
            backgroundColor: 'transparent',
            border: `1px solid ${ramp.hairline}`,
            color: ramp.secondary,
          },
          colorSuccess: { borderColor: alpha(isDark ? brand.successDark : brand.success, 0.4), color: isDark ? brand.successDark : brand.success },
          colorError: { borderColor: alpha(isDark ? brand.dangerDark : brand.danger, 0.4), color: isDark ? brand.dangerDark : brand.danger },
          colorWarning: { borderColor: alpha(isDark ? brand.warningDark : brand.warning, 0.4), color: isDark ? brand.warningDark : brand.warning },
          colorPrimary: { borderColor: ramp.hairline, color: ramp.secondary },
        },
      },
      MuiPaper: {
        styleOverrides: {
          root: { backgroundImage: 'none' },
          outlined: { borderColor: ramp.hairline },
        },
      },
      MuiAlert: {
        styleOverrides: {
          root: {
            borderRadius: 10,
            border: `1px solid ${ramp.hairline}`,
            fontSize: '0.8125rem',
            color: ramp.secondary,
            backgroundColor: ramp.sunken,
          },
          standardInfo: { color: ramp.secondary, backgroundColor: ramp.sunken },
          standardWarning: { color: ramp.secondary, backgroundColor: ramp.sunken },
          standardError: { color: ramp.text, backgroundColor: ramp.sunken },
        },
      },
      MuiTableHead: {
        styleOverrides: {
          root: {
            '& .MuiTableCell-root': {
              color: ramp.muted,
              fontSize: '12px',
              fontWeight: 500,
              borderBottomColor: ramp.hairline,
              paddingBlock: 8,
            },
          },
        },
      },
      MuiTableCell: {
        styleOverrides: {
          root: { borderBottomColor: ramp.hairline, fontFamily: fontSecondary, fontSize: '13px', fontWeight: 400, fontVariantNumeric: 'tabular-nums' },
        },
      },
      // Every hover surface below animates on the same slow spring as the buttons.
      MuiTableRow: {
        styleOverrides: {
          root: {
            transition: `background-color var(--duration-hover) var(--ease-spring-hover)`,
            '&.MuiTableRow-hover:hover': { backgroundColor: ramp.sunken },
          },
        },
      },
      MuiMenuItem: {
        styleOverrides: {
          root: {
            transition: `background-color var(--duration-hover) var(--ease-spring-hover), color var(--duration-hover) var(--ease-spring-hover)`,
          },
        },
      },
      MuiDialog: {
        styleOverrides: { paper: { borderRadius: 14, border: `1px solid ${ramp.hairline}` } },
      },
      MuiDialogTitle: { styleOverrides: { root: { fontFamily: fontPrimary, fontSize: '20px', lineHeight: 1.35, fontWeight: 600, letterSpacing: '-0.025em', paddingBottom: 8 } } },
      MuiInputBase: { styleOverrides: { root: { fontFamily: fontSecondary, fontSize: '13px', fontWeight: 400 } } },
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: 8,
            backgroundColor: ramp.panel,
            transition: `border-color var(--duration-hover) var(--ease-spring-hover)`,
            '& .MuiOutlinedInput-notchedOutline': { borderColor: ramp.hairlineStrong, transition: 'border-color var(--duration-hover) var(--ease-spring-hover)' },
            '&:hover .MuiOutlinedInput-notchedOutline': { borderColor: ramp.text },
            '&.Mui-focused .MuiOutlinedInput-notchedOutline': { borderColor: ramp.text, borderWidth: 1 },
          },
        },
      },
      MuiInputLabel: { styleOverrides: { root: { fontFamily: fontSecondary, fontSize: '13px', fontWeight: 500, '&.Mui-focused': { color: ramp.secondary } } } },
      MuiFormHelperText: { styleOverrides: { root: { fontFamily: fontSecondary, fontSize: '12px', lineHeight: 1.5, fontWeight: 400 } } },
      MuiSelect: { styleOverrides: { icon: { color: ramp.muted } } },
      // MUI derives the tooltip's origin from its placement (inline style), which is already origin-aware.
      MuiTooltip: {
        defaultProps: { enterDelay: 400, enterNextDelay: 0, leaveDelay: 40 },
        styleOverrides: {
          tooltip: {
            backgroundColor: isDark ? ramp.raised : ramp.text,
            color: isDark ? ramp.text : ramp.panel,
            fontFamily: fontSecondary,
            fontSize: '12px',
            fontWeight: 400,
            borderRadius: 6,
            paddingBlock: 6,
            paddingInline: 8,
          },
        },
      },
      // Menus grow out of the control that opened them, never from their own centre.
      // Transition length is pinned: Grow's "auto" timeout derives from menu height and ignored our theme.
      MuiMenu: {
        defaultProps: { transitionDuration: { appear: 720, enter: 720, exit: 480 } },
        styleOverrides: { paper: { transformOrigin: 'top center' } },
      },
      MuiPopover: {
        defaultProps: { transitionDuration: { appear: 720, enter: 720, exit: 480 } },
        styleOverrides: { paper: { transformOrigin: 'top center' } },
      },
      MuiCheckbox: {
        styleOverrides: {
          root: {
            transition: `transform var(--duration-release) var(--ease-spring), color var(--duration-hover) var(--ease-spring-hover)`,
            '&:active': { transform: 'scale(0.9)', transition: `transform var(--duration-press) var(--ease-spring-soft), color var(--duration-hover) var(--ease-spring-hover)` },
          },
        },
      },
      // Material's ripple runs 550ms by default; stretched to match the slower press curve.
      MuiTouchRipple: {
        styleOverrides: {
          root: { '& .MuiTouchRipple-child': { animationDuration: '690ms' } },
        },
      },
      MuiSnackbarContent: {
        styleOverrides: {
          root: { backgroundColor: isDark ? ramp.raised : ramp.text, color: isDark ? ramp.text : ramp.panel, borderRadius: 8, fontFamily: fontSecondary, fontSize: '13px' },
        },
      },
      MuiTabs: {
        styleOverrides: {
          // MUI slides this indicator with left/width, which breaks Emil's transform-only rule; with two tabs, instant reads crisper.
          indicator: { backgroundColor: ramp.text, height: 2, transition: 'none' },
        },
      },
      MuiTab: {
        styleOverrides: {
          root: {
            textTransform: 'none',
            fontSize: '13px',
            fontWeight: 400,
            minHeight: 40,
            color: ramp.muted,
            transition: `color var(--duration-hover) var(--ease-spring-hover)`,
            '&.Mui-selected': { color: ramp.text },
          },
        },
      },
      MuiLink: {
        defaultProps: { underline: 'hover' },
        styleOverrides: {
          root: { transition: `color var(--duration-hover) var(--ease-spring-hover)` },
        },
      },
      MuiDivider: { styleOverrides: { root: { borderColor: ramp.hairline } } },
      MuiAvatar: { styleOverrides: { root: { fontWeight: 500, fontSize: '0.8125rem' } } },
    },
  });
}
