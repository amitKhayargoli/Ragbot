import { Suspense, lazy, useState, type FormEvent } from 'react';
import {
  Alert,
  Avatar,
  Box,
  Button,
  CircularProgress,
  IconButton,
  InputAdornment,
  Paper,
  Stack,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import type { PaletteMode } from '@mui/material';
import DarkModeOutlined from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlined from '@mui/icons-material/LightModeOutlined';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import mascotUrl from '../../chat-widget/src/components/chatbot/assets/bot-idle.webp';

// The shader bundle behind this visual is ~80 kB gzip. Loading it lazily lets the sign-in form
// paint first and keeps it out of the dashboard bundle entirely.
const MeshGradient = lazy(() => import('@/components/ui/mesh-gradient').then((mod) => ({ default: mod.MeshGradient })));

interface LoginScreenProps {
  mode: PaletteMode;
  initialError?: string;
  onToggleTheme: () => void;
  onLogin: (email: string, password: string) => Promise<void>;
}

export function LoginScreen({ mode, initialError = '', onToggleTheme, onLogin }: LoginScreenProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(initialError);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!email.trim() || !password) return;
    setSubmitting(true);
    setError('');
    try {
      await onLogin(email.trim(), password);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Sign in failed. Try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const themeLabel = `Use ${mode === 'dark' ? 'light' : 'dark'} theme`;

  return (
    <Box className={`login-screen login-screen--${mode}`}>
      <Box component="section" className="login-rail" aria-label="About Ragbot">
        <Suspense fallback={null}>
          <MeshGradient
            className="login-rail-mesh"
            colors={["#15141c", "#2d2547", "#5c4d9e", "#131218"]}
            speed={0.35}
            distortion={0.75}
            swirl={0.42}
            swirlIterations={5}
            softness={0.9}
            shape="wave"
            shapeScale={0.72}
            scale={1.35}
            rotation={112}
          />
        </Suspense>
        <Box className="login-rail-content">
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Avatar src={mascotUrl} variant="rounded" className="login-rail-avatar" />
          <Box>
            <Typography component="p" className="login-rail-name">Ragbot</Typography>
            <Typography component="p" className="login-rail-sub">Knowledge studio</Typography>
          </Box>
        </Stack>

        <Box className="login-rail-foot">
          <Box className="login-rail-copy">
            <Typography component="p" className="login-rail-title">
              Every answer stays tied to a source you own
            </Typography>
            <Typography component="p" className="login-rail-description">
              Add a website, review what gets scraped, and shape the assistant that answers from it
            </Typography>
          </Box>

          <Box className="login-rail-sources">
            <Typography component="p" className="login-rail-source-label">Serving</Typography>
            <Typography component="p" className="login-rail-source-list">
              WorldTVGo · NewITVenture · MiravoStream
            </Typography>
          </Box>
        </Box>
        </Box>
      </Box>

      <Box component="main" className="login-form-pane">
        <Box className="login-form-column">
          <Box className="login-form-top">
            <Tooltip title={themeLabel}>
              <IconButton className="login-theme-toggle" onClick={onToggleTheme} aria-label={themeLabel}>
                {mode === 'dark' ? <LightModeOutlined /> : <DarkModeOutlined />}
              </IconButton>
            </Tooltip>
          </Box>

          <Paper component="form" variant="outlined" className="login-card" onSubmit={submit} noValidate>
            <Typography component="h1" className="login-card-title">Sign in to Ragbot</Typography>
            <Typography component="p" className="login-card-subtitle">Use your dashboard account</Typography>

            {error && <Alert severity="error" className="login-card-alert">{error}</Alert>}

            <Stack spacing={2}>
              <TextField
                autoFocus
                fullWidth
                required
                type="email"
                label="Email address"
                size="medium"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                inputProps={{ maxLength: 320 }}
              />
              <TextField
                fullWidth
                required
                type={showPassword ? 'text' : 'password'}
                label="Password"
                size="medium"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                inputProps={{ maxLength: 1024 }}
                InputProps={{
                  endAdornment: (
                    <InputAdornment position="end">
                      <IconButton
                        edge="end"
                        onClick={() => setShowPassword((current) => !current)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                      >
                        {showPassword ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
                      </IconButton>
                    </InputAdornment>
                  ),
                }}
              />
              <Button
                type="submit"
                variant="contained"
                size="large"
                disabled={submitting || !email.trim() || !password}
                startIcon={submitting ? <CircularProgress size={17} color="inherit" /> : undefined}
              >
                {submitting ? 'Signing in…' : 'Sign in'}
              </Button>
            </Stack>
          </Paper>
        </Box>
      </Box>
    </Box>
  );
}

export function SessionLoading() {
  return (
    <Box className="session-loading" role="status" aria-label="Checking your session">
      <Avatar src={mascotUrl} variant="rounded" className="session-loading-avatar" />
      <CircularProgress size={24} />
      <Typography color="text.secondary">Checking your session…</Typography>
    </Box>
  );
}
