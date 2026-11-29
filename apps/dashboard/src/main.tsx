import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { CssBaseline, Paper, Stack, ThemeProvider, Typography, createTheme } from '@mui/material';

const theme = createTheme({ palette: { mode: 'light' } });
const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1';

function App() {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <Stack minHeight="100vh" alignItems="center" justifyContent="center" padding={3}>
        <Paper component="main" elevation={2} sx={{ maxWidth: 640, width: '100%', p: 4 }}>
          <Typography component="h1" variant="h4" gutterBottom>
            Ragbot Dashboard
          </Typography>
          <Typography color="text.secondary">
            Foundation shell. Feature screens arrive in later phases.
          </Typography>
          <Typography component="p" variant="body2" sx={{ mt: 3 }}>
            API: {apiBaseUrl}
          </Typography>
        </Paper>
      </Stack>
    </ThemeProvider>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
