import { Suspense, lazy, useCallback, useEffect, useMemo, useState, type ChangeEvent, type FormEvent, type ReactNode } from 'react';
import {
  Alert,
  AppBar,
  Avatar,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  CssBaseline,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Drawer,
  IconButton,
  InputAdornment,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Snackbar,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  ThemeProvider,
  Tabs,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
} from '@mui/material';
import type { PaletteMode } from '@mui/material';
import AddRounded from '@mui/icons-material/AddRounded';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import CheckCircleRounded from '@mui/icons-material/CheckCircleRounded';
import ChevronRightRounded from '@mui/icons-material/ChevronRightRounded';
import CloudUploadOutlined from '@mui/icons-material/CloudUploadOutlined';
import ContentCopyRounded from '@mui/icons-material/ContentCopyRounded';
import DarkModeOutlined from '@mui/icons-material/DarkModeOutlined';
import DashboardRounded from '@mui/icons-material/DashboardRounded';
import DeleteOutlineRounded from '@mui/icons-material/DeleteOutlineRounded';
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import ExpandMoreRounded from '@mui/icons-material/ExpandMoreRounded';
import LanguageRounded from '@mui/icons-material/LanguageRounded';
import LightModeOutlined from '@mui/icons-material/LightModeOutlined';
import LogoutRounded from '@mui/icons-material/LogoutRounded';
import MenuRounded from '@mui/icons-material/MenuRounded';
import OpenInNewRounded from '@mui/icons-material/OpenInNewRounded';
import PreviewRounded from '@mui/icons-material/PreviewRounded';
import RefreshRounded from '@mui/icons-material/RefreshRounded';
import RocketLaunchOutlined from '@mui/icons-material/RocketLaunchOutlined';
import SearchRounded from '@mui/icons-material/SearchRounded';
import SaveRounded from '@mui/icons-material/SaveRounded';
import SmartToyOutlined from '@mui/icons-material/SmartToyOutlined';
import TuneRounded from '@mui/icons-material/TuneRounded';
// Only the scraped-content preview renders Markdown; keep its parser out of the dashboard shell.
const ReactMarkdown = lazy(() => import('react-markdown'));
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import mascotUrl from '../../chat-widget/src/components/chatbot/assets/bot-idle.webp';
import { AuthApiError, getCurrentUser, login, logout, type DashboardUser } from './authApi';
import { LoginScreen, SessionLoading } from './LoginScreen';
import { createChatbot, createDeployment, defaultChatbotConfiguration, listChatbots, listDeployments, updateChatbot, updateDeployment, type ChatbotInput } from './chatbotApi';
import { loadDashboardState, resetDashboardState, saveDashboardState } from './mockRepository';
import { createRagbotTheme } from './theme';
import type { Chatbot, ChatbotConfiguration, CrawlOptions, CrawlRun, DashboardState, Deployment, DiscoveredPage, DocumentPreview, DocumentSource, KnowledgeBase, SourceStatus, WebsitePagePreview, WebsiteSource } from './types';
import { ApiError, createKnowledgeBase, createTextDocument, createWebsiteSource, deleteTextDocument, deleteWebsiteSource, getCrawlRun, getDocumentPreview, getWebsitePagePreview, ingestWebsiteSelection, listKnowledgeBases, listTextDocuments, listWebsitePages, listWebsiteSources, rediscoverWebsite, reingestDocument, uploadPdfDocument } from './websiteApi';
import { buildWidgetEmbedCode, buildWidgetLink } from './widgetLink';

const DRAWER_WIDTH = 272;
const THEME_KEY = 'ragbot.dashboard.theme';
const KNOWLEDGE_BASE_KEY = 'ragbot.dashboard.knowledge-base';
const pageTitles: Record<string, { eyebrow: string; title: string; description: string }> = {
  '/knowledge': { eyebrow: 'Knowledge base', title: 'Teach Ragbot what matters', description: 'Keep website pages, PDFs, and written guidance current in one place.' },
  '/knowledge/websites': { eyebrow: 'Knowledge base / Websites', title: 'Website sources', description: 'Crawl public pages, review what was found, and choose what Ragbot can use.' },
  '/chatbots': { eyebrow: 'Workspace / Chatbots', title: 'Chatbots', description: 'One assistant per website, each locked to a knowledge base and a deployment origin.' },
  '/knowledge/documents': { eyebrow: 'Knowledge base / Documents', title: 'Documents & text', description: 'Add reference PDFs or paste internal guidance for grounded answers.' },
};

function formatDate(value: string | null) {
  if (!value) return 'Not crawled yet';
  return new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(value));
}

function formatBytes(value: number) {
  if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

function userInitials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase();
}

const statusMeta: Record<SourceStatus, { label: string; tone: string }> = {
  ready: { label: 'Ready', tone: 'status--ready' },
  discovering: { label: 'Discovering', tone: 'status--busy' },
  awaiting_selection: { label: 'Review pages', tone: 'status--review' },
  queued: { label: 'Queued', tone: 'status--busy' },
  processing: { label: 'Processing', tone: 'status--busy' },
  failed: { label: 'Needs attention', tone: 'status--failed' },
};

function isActiveRun(run: CrawlRun | null | undefined) {
  return Boolean(run && ['queued', 'claimed', 'processing'].includes(run.status));
}

function visiblePageCount(site: WebsiteSource) {
  return site.latestRun?.kind === 'discovery' && isActiveRun(site.latestRun)
    ? site.latestRun.pageCount
    : site.pageCount;
}

function StatusChip({ status }: { status: SourceStatus }) {
  const meta = statusMeta[status];
  return <span className={`status ${meta.tone}`}><span className="status-dot" aria-hidden="true" />{meta.label}</span>;
}

function App() {
  const systemDark = useMediaQuery('(prefers-color-scheme: dark)');
  const [mode, setMode] = useState<PaletteMode>(() => (localStorage.getItem(THEME_KEY) as PaletteMode | null) ?? (systemDark ? 'dark' : 'light'));
  const theme = useMemo(() => createRagbotTheme(mode), [mode]);
  const [state, setState] = useState<DashboardState>(() => loadDashboardState());
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [knowledgeBaseId, setKnowledgeBaseId] = useState('');
  const [websites, setWebsites] = useState<WebsiteSource[]>([]);
  const [knowledgeBaseDialogOpen, setKnowledgeBaseDialogOpen] = useState(false);
  const [apiError, setApiError] = useState('');
  const [mobileOpen, setMobileOpen] = useState(false);
  const [message, setMessage] = useState('');
  const [authStatus, setAuthStatus] = useState<'checking' | 'anonymous' | 'authenticated'>('checking');
  const [user, setUser] = useState<DashboardUser | null>(null);
  const [authError, setAuthError] = useState('');

  useEffect(() => saveDashboardState(state), [state]);
  useEffect(() => localStorage.setItem(THEME_KEY, mode), [mode]);

  useEffect(() => {
    const controller = new AbortController();
    void getCurrentUser(controller.signal)
      .then((currentUser) => {
        setUser(currentUser);
        setAuthStatus('authenticated');
        setAuthError('');
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') return;
        setUser(null);
        setAuthStatus('anonymous');
        if (!(error instanceof AuthApiError && error.status === 401)) {
          setAuthError(error instanceof Error ? error.message : 'Could not check your session.');
        }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const sessionExpired = () => {
      setUser(null);
      setAuthStatus('anonymous');
      setKnowledgeBases([]);
      setKnowledgeBaseId('');
      setWebsites([]);
      setAuthError('Your session expired. Sign in again to continue.');
    };
    window.addEventListener('ragbot:session-expired', sessionExpired);
    return () => window.removeEventListener('ragbot:session-expired', sessionExpired);
  }, []);

  useEffect(() => {
    if (!user) {
      setKnowledgeBases([]);
      setKnowledgeBaseId('');
      setWebsites([]);
      return;
    }
    const controller = new AbortController();
    listKnowledgeBases(controller.signal).then((items) => {
      setKnowledgeBases(items);
      const saved = localStorage.getItem(KNOWLEDGE_BASE_KEY);
      setKnowledgeBaseId(items.find((item) => item.id === saved)?.id ?? items[0]?.id ?? '');
      if (!items.length) setKnowledgeBaseDialogOpen(true);
      setApiError('');
    }).catch((error) => {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setApiError(error instanceof Error ? error.message : 'Could not load knowledge bases.');
    });
    return () => controller.abort();
  }, [user]);

  const reloadWebsites = useCallback(async (id: string, signal?: AbortSignal) => {
    if (!id) { setWebsites([]); return; }
    try {
      setWebsites(await listWebsiteSources(id, signal));
      setApiError('');
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setApiError(error instanceof Error ? error.message : 'Could not load website sources.');
    }
  }, []);

  const reloadDocuments = useCallback(async (id: string, signal?: AbortSignal) => {
    if (!id) return;
    try {
      const documents = await listTextDocuments(id, signal);
      const localTextSources = loadDashboardState().documents.filter(
        (document): document is Extract<DocumentSource, { kind: 'text' }> =>
          document.kind === 'text' && document.id.startsWith('text-'),
      );
      const knownTitles = new Set(documents.map((document) => document.title));
      for (const source of localTextSources) {
        if (!knownTitles.has(source.title) && source.content.trim()) {
          await createTextDocument(id, source.title, source.content);
        }
      }
      const syncedDocuments = localTextSources.length ? await listTextDocuments(id, signal) : documents;
      setState((current) => ({
        ...current,
        documents: syncedDocuments,
      }));
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setApiError(error instanceof Error ? error.message : 'Could not load text sources.');
    }
  }, []);

  useEffect(() => {
    if (!knowledgeBaseId) { setWebsites([]); return; }
    localStorage.setItem(KNOWLEDGE_BASE_KEY, knowledgeBaseId);
    const controller = new AbortController();
    void reloadWebsites(knowledgeBaseId, controller.signal);
    void reloadDocuments(knowledgeBaseId, controller.signal);
    return () => controller.abort();
  }, [knowledgeBaseId, reloadDocuments, reloadWebsites]);

  const addKnowledgeBase = async (name: string) => {
    try {
      const created = await createKnowledgeBase(name);
      setKnowledgeBases((current) => [...current, created].sort((a, b) => a.name.localeCompare(b.name)));
      setKnowledgeBaseId(created.id);
      setKnowledgeBaseDialogOpen(false);
      setMessage('Knowledge base created.');
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Could not create the knowledge base.');
    }
  };

  const toggleTheme = () => setMode((current) => current === 'dark' ? 'light' : 'dark');
  const signIn = async (email: string, password: string) => {
    const currentUser = await login(email, password);
    setUser(currentUser);
    setAuthStatus('authenticated');
    setAuthError('');
  };
  const signOut = async () => {
    try {
      await logout();
      setUser(null);
      setAuthStatus('anonymous');
      setKnowledgeBases([]);
      setKnowledgeBaseId('');
      setWebsites([]);
      setAuthError('');
    } catch (error) {
      setApiError(error instanceof Error ? error.message : 'Could not sign out.');
    }
  };

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {authStatus === 'checking' ? <SessionLoading /> : !user ? (
        <LoginScreen mode={mode} initialError={authError} onToggleTheme={toggleTheme} onLogin={signIn} />
      ) : <>
        <DashboardShell
          mobileOpen={mobileOpen}
          onMobileToggle={() => setMobileOpen((value) => !value)}
          mode={mode}
          onToggleTheme={toggleTheme}
          onReset={() => { setState(resetDashboardState()); setMessage('Demo document data restored.'); }}
          knowledgeBases={knowledgeBases}
          knowledgeBaseId={knowledgeBaseId}
          onKnowledgeBaseChange={setKnowledgeBaseId}
          onNewKnowledgeBase={() => setKnowledgeBaseDialogOpen(true)}
          user={user}
          onLogout={() => { void signOut(); }}
        >
          {apiError && <Alert severity="warning" sx={{ mb: 2 }}>{apiError}</Alert>}
          <Routes>
            <Route path="/knowledge" element={<Overview state={state} websites={websites} knowledgeBaseName={knowledgeBases.find((item) => item.id === knowledgeBaseId)?.name ?? ''} />} />
            <Route path="/knowledge/websites" element={<Websites knowledgeBaseId={knowledgeBaseId} websites={websites} setWebsites={setWebsites} reload={() => reloadWebsites(knowledgeBaseId)} notify={setMessage} />} />
            <Route path="/knowledge/documents" element={<Documents knowledgeBaseId={knowledgeBaseId} state={state} setState={setState} notify={setMessage} />} />
            <Route path="/chatbots" element={<Chatbots knowledgeBases={knowledgeBases} knowledgeBaseId={knowledgeBaseId} notify={setMessage} />} />
            <Route path="*" element={<Navigate to="/knowledge" replace />} />
          </Routes>
        </DashboardShell>
        <KnowledgeBaseDialog open={knowledgeBaseDialogOpen} onClose={() => { if (knowledgeBases.length) setKnowledgeBaseDialogOpen(false); }} onSubmit={addKnowledgeBase} required={!knowledgeBases.length} />
        <Snackbar open={Boolean(message)} autoHideDuration={3500} onClose={() => setMessage('')} message={message} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} sx={{ right: { md: 24 }, bottom: { md: 24 } }} />
      </>}
    </ThemeProvider>
  );
}

function DashboardShell({ children, mobileOpen, onMobileToggle, mode, onToggleTheme, onReset, knowledgeBases, knowledgeBaseId, onKnowledgeBaseChange, onNewKnowledgeBase, user, onLogout }: { children: ReactNode; mobileOpen: boolean; onMobileToggle: () => void; mode: PaletteMode; onToggleTheme: () => void; onReset: () => void; knowledgeBases: KnowledgeBase[]; knowledgeBaseId: string; onKnowledgeBaseChange: (id: string) => void; onNewKnowledgeBase: () => void; user: DashboardUser; onLogout: () => void }) {
  const location = useLocation();
  const navigate = useNavigate();
  const mobile = useMediaQuery((theme) => theme.breakpoints.down('md'));
  const meta = pageTitles[location.pathname] ?? pageTitles['/knowledge'];

  const navItems = [
    { label: 'Overview', path: '/knowledge', icon: <DashboardRounded /> },
    { label: 'Websites', path: '/knowledge/websites', icon: <LanguageRounded /> },
    { label: 'Documents & text', path: '/knowledge/documents', icon: <DescriptionOutlined /> },
    { label: 'Chatbots', path: '/chatbots', icon: <SmartToyOutlined /> },
  ];

  const drawer = (
    <Box className="sidebar">
      <Stack direction="row" alignItems="center" spacing={1.25} className="brand-lockup">
        <Avatar src={mascotUrl} variant="rounded" className="brand-avatar" />
        <Box><Typography className="brand-name">Ragbot</Typography><Typography className="brand-sub">Knowledge studio</Typography></Box>
      </Stack>
      <Typography className="nav-label nav-label--first">Knowledge base</Typography>
      <Select size="small" fullWidth value={knowledgeBaseId} onChange={(event) => onKnowledgeBaseChange(event.target.value)} className="chatbot-select" IconComponent={ExpandMoreRounded} displayEmpty>
        {!knowledgeBases.length && <MenuItem value="" disabled>No knowledge bases</MenuItem>}
        {knowledgeBases.map((item) => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}
      </Select>
      <Button size="small" startIcon={<AddRounded />} onClick={onNewKnowledgeBase} sx={{ mt: 1 }}>New knowledge base</Button>
      <Typography className="nav-label" sx={{ mt: 2.5 }}>Workspace</Typography>
      <List disablePadding>
        {navItems.map((item) => (
          <ListItemButton key={item.path} selected={location.pathname === item.path} onClick={() => { navigate(item.path); if (mobile) onMobileToggle(); }}>
            <ListItemIcon>{item.icon}</ListItemIcon><ListItemText primary={item.label} />
          </ListItemButton>
        ))}
      </List>
      <Box sx={{ flex: 1 }} />
      <Box className="sidebar-foot">
        <Button size="small" onClick={onReset}>Reset demo documents</Button>
      </Box>
    </Box>
  );

  return (
    <Box sx={{ display: 'flex', minHeight: '100dvh' }}>
      <AppBar position="fixed" color="inherit" elevation={0} className="topbar" sx={{ ml: { md: `${DRAWER_WIDTH}px` }, width: { md: `calc(100% - ${DRAWER_WIDTH}px)` } }}>
        <Toolbar>
          <IconButton onClick={onMobileToggle} sx={{ display: { md: 'none' }, mr: 1 }} aria-label="Open navigation"><MenuRounded /></IconButton>
          <Box sx={{ flex: 1 }}><Typography variant="caption" className="stamp" color="text.secondary">{meta.eyebrow}</Typography></Box>
          <Tooltip title={`Use ${mode === 'dark' ? 'light' : 'dark'} theme`}><IconButton onClick={onToggleTheme} aria-label={`Use ${mode === 'dark' ? 'light' : 'dark'} theme`}>{mode === 'dark' ? <LightModeOutlined /> : <DarkModeOutlined />}</IconButton></Tooltip>
          <Divider orientation="vertical" flexItem sx={{ mx: 1.5, my: 1.4 }} />
          <Box sx={{ display: { xs: 'none', sm: 'block' }, mr: 1.25, textAlign: 'right' }}><Typography variant="body2" fontWeight={500} lineHeight={1.2}>{user.fullName}</Typography><Typography variant="caption" color="text.secondary">{user.email}</Typography></Box>
          <Avatar sx={{ width: 30, height: 30, bgcolor: 'primary.main', fontSize: 12, fontWeight: 500 }}>{userInitials(user.fullName)}</Avatar>
          <Tooltip title="Sign out"><IconButton onClick={onLogout} aria-label="Sign out" sx={{ ml: .5 }}><LogoutRounded /></IconButton></Tooltip>
        </Toolbar>
      </AppBar>
      <Box component="nav" sx={{ width: { md: DRAWER_WIDTH }, flexShrink: { md: 0 } }} aria-label="Dashboard navigation">
        <Drawer variant="temporary" open={mobileOpen} onClose={onMobileToggle} ModalProps={{ keepMounted: true }} sx={{ display: { xs: 'block', md: 'none' }, '& .MuiDrawer-paper': { width: DRAWER_WIDTH } }}>{drawer}</Drawer>
        <Drawer variant="permanent" open sx={{ display: { xs: 'none', md: 'block' }, '& .MuiDrawer-paper': { width: DRAWER_WIDTH } }}>{drawer}</Drawer>
      </Box>
      <Box component="main" sx={{ flex: 1, minWidth: 0, pt: '64px' }}>
        <Box className="page-container">
          <Box className="page-heading"><Typography variant="h4" component="h1">{meta.title}</Typography><Typography color="text.secondary">{meta.description}</Typography></Box>
          {children}
        </Box>
      </Box>
    </Box>
  );
}

function Overview({ state, websites, knowledgeBaseName }: { state: DashboardState; websites: WebsiteSource[]; knowledgeBaseName: string }) {
  const navigate = useNavigate();
  const pageCount = websites.reduce((sum, site) => sum + site.selectedPageCount, 0);
  const pdfCount = state.documents.filter((doc) => doc.kind === 'pdf').length;
  const readyCount = [...websites, ...state.documents].filter((source) => source.status === 'ready').length;
  const lastCrawl = websites.reduce<string | null>((latest, site) => (site.lastCrawledAt && (!latest || site.lastCrawledAt > latest) ? site.lastCrawledAt : latest), null);
  return (
    <Stack spacing={3}>
      <div className="metric-grid">
        <Metric label="Website sources" value={websites.length} note={`${pageCount} page${pageCount === 1 ? '' : 's'} included`} />
        <Metric label="Documents & text" value={state.documents.length} note={`${pdfCount} PDF${pdfCount === 1 ? '' : 's'}`} />
        <Metric label="Ready sources" value={readyCount} note="Available to Ragbot" />
      </div>
      <Paper variant="outlined" className="hero-card">
        <div className="hero-copy">
          <Typography component="h2">What this knowledge base answers from</Typography>
          <Typography component="p">Every answer is built from the sources below. Add a website, upload a PDF, or write guidance, then review each source before Ragbot uses it.</Typography>
          <div className="hero-actions">
            <Button variant="contained" startIcon={<LanguageRounded />} onClick={() => navigate('/knowledge/websites')}>Add a website</Button>
            <Button variant="outlined" startIcon={<DescriptionOutlined />} onClick={() => navigate('/knowledge/documents')}>Add documents</Button>
          </div>
        </div>
        <div className="hero-ledger">
          <div className="ledger-row"><span className="ledger-key">Knowledge base</span><span className="ledger-value">{knowledgeBaseName || 'None selected'}</span></div>
          <div className="ledger-row"><span className="ledger-key">Websites</span><span className="ledger-value">{websites.length}</span></div>
          <div className="ledger-row"><span className="ledger-key">Pages included</span><span className="ledger-value">{pageCount}</span></div>
          <div className="ledger-row"><span className="ledger-key">Documents</span><span className="ledger-value">{state.documents.length}</span></div>
          <div className="ledger-row"><span className="ledger-key">Last crawl</span><span className="ledger-value">{formatDate(lastCrawl)}</span></div>
        </div>
      </Paper>
      <div className="overview-columns">
        <SourceSummary title="Websites" count={websites.length} onOpen={() => navigate('/knowledge/websites')} rows={websites.map((site) => ({ title: site.name, subtitle: `${site.selectedPageCount} page${site.selectedPageCount === 1 ? '' : 's'}`, status: site.status }))} />
        <SourceSummary title="Documents & text" count={state.documents.length} onOpen={() => navigate('/knowledge/documents')} rows={state.documents.map((doc) => ({ title: doc.title, subtitle: doc.kind === 'pdf' ? formatBytes(doc.size) : `${doc.content.length} characters`, status: doc.status }))} />
      </div>
    </Stack>
  );
}

function Metric({ label, value, note }: { label: string; value: number; note: string }) {
  return <Paper variant="outlined" className="metric-card"><span className="metric-label">{label}</span><span className="metric-value">{value}</span><span className="metric-note">{note}</span></Paper>;
}

function SourceSummary({ title, count, rows, onOpen }: { title: string; count: number; rows: { title: string; subtitle: string; status: SourceStatus }[]; onOpen: () => void }) {
  return (
    <Paper variant="outlined" className="summary-card">
      <div className="summary-head"><Typography variant="h6">{title}</Typography><span className="summary-count">{count}</span></div>
      <div className="summary-rows">
        {rows.slice(0, 3).map((row) => (
          <div key={row.title} className="summary-row">
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="summary-row-title">{row.title}</div>
              <div className="summary-row-meta">{row.subtitle}</div>
            </div>
            <StatusChip status={row.status} />
          </div>
        ))}
      </div>
      <Button size="small" endIcon={<ChevronRightRounded />} onClick={onOpen}>Manage {title.toLowerCase()}</Button>
    </Paper>
  );
}

function Websites({ knowledgeBaseId, websites, setWebsites, reload, notify }: { knowledgeBaseId: string; websites: WebsiteSource[]; setWebsites: React.Dispatch<React.SetStateAction<WebsiteSource[]>>; reload: () => Promise<void>; notify: (message: string) => void }) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [selectedId, setSelectedId] = useState('');
  const [search, setSearch] = useState('');
  const [pages, setPages] = useState<DiscoveredPage[]>([]);
  const [selectionRevision, setSelectionRevision] = useState(0);
  const [savedSelection, setSavedSelection] = useState('');
  const [saving, setSaving] = useState(false);
  const [ingestionError, setIngestionError] = useState('');
  const [previewPage, setPreviewPage] = useState<DiscoveredPage | null>(null);
  const selected = websites.find((site) => site.id === selectedId) ?? websites[0];

  useEffect(() => {
    if (!selectedId && websites[0]) setSelectedId(websites[0].id);
    if (selectedId && !websites.some((site) => site.id === selectedId)) setSelectedId(websites[0]?.id ?? '');
  }, [selectedId, websites]);

  const loadPages = useCallback(async (sourceId: string) => {
    try {
      const result = await listWebsitePages(sourceId);
      setPages(result.pages);
      setSelectionRevision(result.selectionRevision);
      setSavedSelection(result.pages.filter((page) => page.included).map((page) => page.id).sort().join(','));
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not load discovered pages.');
    }
  }, [notify]);

  useEffect(() => {
    if (!selected?.id) { setPages([]); return; }
    void loadPages(selected.id);
  }, [loadPages, selected?.id, selected?.pageCount, selected?.selectionRevision]);

  useEffect(() => {
    const active = websites.filter((site) => isActiveRun(site.latestRun));
    if (!active.length) return;
    let stopped = false;
    const poll = async () => {
      if (stopped || document.hidden) return;
      try {
        const runs = await Promise.all(active.map((site) => getCrawlRun(site.id, site.latestRun!.id)));
        if (stopped) return;
        setWebsites((current) => {
          let changed = false;
          const next = current.map((site) => {
            const run = runs.find((item) => item.id === site.latestRun?.id);
            if (!run || (run.status === site.latestRun?.status && run.pageCount === site.latestRun.pageCount)) return site;
            changed = true;
            return { ...site, latestRun: run };
          });
          return changed ? next : current;
        });
        const selectedRun = runs.find((run) => run.id === selected?.latestRun?.id);
        if (selected?.id && selectedRun?.kind === 'discovery' && selectedRun.pageCount !== selected.latestRun?.pageCount) {
          await loadPages(selected.id);
        }
        if (runs.some((run) => run.status === 'completed' || run.status === 'failed')) await reload();
      } catch (error) {
        if (!stopped) notify(error instanceof Error ? error.message : 'Could not refresh crawl status.');
      }
    };
    const interval = window.setInterval(() => { void poll(); }, 3000);
    const onVisibility = () => { if (!document.hidden) void poll(); };
    document.addEventListener('visibilitychange', onVisibility);
    void poll();
    return () => { stopped = true; window.clearInterval(interval); document.removeEventListener('visibilitychange', onVisibility); };
  }, [loadPages, notify, reload, selected?.id, selected?.latestRun?.id, selected?.latestRun?.pageCount, setWebsites, websites]);

  const handleActionError = (error: unknown, fallback: string) => {
    const message = error instanceof Error ? error.message : fallback;
    if (error instanceof ApiError && error.status === 503) setIngestionError(message);
    notify(message);
  };

  const addWebsite = async (url: string, options: CrawlOptions) => {
    if (!knowledgeBaseId) { notify('Create or select a knowledge base first.'); return; }
    try {
      const site = await createWebsiteSource(knowledgeBaseId, url, options);
      setWebsites((current) => [site, ...current]);
      setSelectedId(site.id);
      setDialogOpen(false);
      setIngestionError('');
      notify('Website added. Discovering public pages now.');
    } catch (error) { handleActionError(error, 'Could not add the website.'); }
  };

  const recrawl = async (site: WebsiteSource) => {
    try {
      const run = await rediscoverWebsite(site.id);
      setWebsites((current) => current.map((item) => item.id === site.id ? { ...item, status: 'discovering', latestRun: run, error: undefined } : item));
      setIngestionError('');
      notify('Rediscovery queued. Existing page selections will be preserved.');
    } catch (error) { handleActionError(error, 'Could not rediscover the website.'); }
  };

  const remove = async (site: WebsiteSource) => {
    if (!window.confirm('Remove this website and immediately deactivate all indexed pages?')) return;
    try {
      await deleteWebsiteSource(site.id);
      setWebsites((current) => current.filter((item) => item.id !== site.id));
      setSelectedId('');
      setPages([]);
      notify('Website removed and its indexed content deactivated.');
    } catch (error) { handleActionError(error, 'Could not remove the website.'); }
  };

  const selectionKey = pages.filter((page) => page.included && page.discoveryStatus === 'discovered').map((page) => page.id).sort().join(',');
  const discoveryRun = selected?.latestRun?.kind === 'discovery' && isActiveRun(selected.latestRun) ? selected.latestRun : null;
  const dirty = selectionKey !== savedSelection;
  const saveAndIngest = async () => {
    if (!selected || !selectionKey) return;
    setSaving(true);
    try {
      const result = await ingestWebsiteSelection(selected.id, selectionRevision, selectionKey.split(','));
      setSelectionRevision(result.selectionRevision);
      setSavedSelection(selectionKey);
      setWebsites((current) => current.map((item) => item.id === selected.id ? { ...item, status: 'queued', selectionRevision: result.selectionRevision, selectedPageCount: selectionKey.split(',').length, latestRun: result.run, error: undefined } : item));
      setIngestionError('');
      notify('Selection saved. Website content is queued for indexing.');
    } catch (error) {
      if (error instanceof ApiError && error.code === 'selection_revision_conflict') {
        await loadPages(selected.id);
        await reload();
        notify('The discovered page list changed. Review the refreshed selection and try again.');
      } else handleActionError(error, 'Could not start website ingestion.');
    } finally { setSaving(false); }
  };

  const updatePages = (next: DiscoveredPage[]) => setPages(next);
  const filteredPages = pages.filter((page) => `${page.title} ${page.url}`.toLowerCase().includes(search.toLowerCase()));
  return <Stack spacing={3}>
    {ingestionError && <Alert severity="warning">{ingestionError}</Alert>}
    <div className="notice"><Alert severity="info" variant="outlined">URLs are discovered from the site sitemap and public links. Select the pages Ragbot should use before ingestion.</Alert><Button variant="contained" startIcon={<AddRounded />} onClick={() => setDialogOpen(true)}>Add website</Button></div>
    <Paper variant="outlined" className="content-card">
      <Stack direction="row" alignItems="center" justifyContent="space-between" mb={2}><Box><Typography variant="h6">Sources</Typography><Typography variant="body2" color="text.secondary">{websites.length} website{websites.length === 1 ? '' : 's'}</Typography></Box><Button size="small" startIcon={<RefreshRounded />} onClick={() => void reload()}>Refresh status</Button></Stack>
      {websites.length === 0 ? <EmptyState icon={<LanguageRounded />} title="No websites yet" body={knowledgeBaseId ? 'Add a public URL to start building this knowledge base.' : 'Create or select a knowledge base first.'} action={knowledgeBaseId ? <Button variant="contained" onClick={() => setDialogOpen(true)}>Add website</Button> : undefined} /> : <Stack spacing={1}>{websites.map((site) => <Paper key={site.id} variant="outlined" className={`source-row ${selected?.id === site.id ? 'selected' : ''}`} onClick={() => setSelectedId(site.id)}><span className="source-icon"><LanguageRounded /></span><Box sx={{ flex: 1, minWidth: 0 }}><div className="source-title">{site.name}</div><div className="source-url">{site.url}</div></Box><span className="source-meta"><span>{visiblePageCount(site)} page{visiblePageCount(site) === 1 ? '' : 's'}</span><span>{formatDate(site.lastCrawledAt)}</span><StatusChip status={site.status} /></span></Paper>)}</Stack>}
    </Paper>
    {selected && <Paper variant="outlined" className="content-card">
        <Stack direction={{ xs: 'column', md: 'row' }} gap={2} alignItems={{ md: 'center' }} justifyContent="space-between"><Box><Stack direction="row" alignItems="center" gap={1}><Typography variant="h6">Review pages</Typography><span className="summary-count">{pages.filter((page) => page.included).length} included</span></Stack><Typography variant="body2" color="text.secondary">Choose which pages Ragbot may use when answering.</Typography></Box><Stack direction="row" gap={1} alignItems="center" className="review-actions"><Button variant="outlined" startIcon={<RefreshRounded />} disabled={isActiveRun(selected.latestRun)} onClick={() => void recrawl(selected)}>Rediscover</Button><Tooltip title="Remove website"><IconButton color="error" onClick={() => void remove(selected)} aria-label="Remove website"><DeleteOutlineRounded /></IconButton></Tooltip></Stack></Stack>
       {selected.status === 'failed' && selected.error && <Alert severity="error" sx={{ mt: 2 }}>{selected.error}</Alert>}
       {selected.latestRun?.kind === 'discovery' && selected.latestRun.status === 'completed' && selected.latestRun.failedCount > 0 && <Alert severity="warning" sx={{ mt: 2 }}>{selected.latestRun.failedCount} page{selected.latestRun.failedCount === 1 ? '' : 's'} could not be read. Open the page preview to see what the website returned.</Alert>}
       {discoveryRun && <Box sx={{ mt: 2 }} role="status" aria-live="polite"><Typography variant="body2" fontWeight={600}>{discoveryRun.status === 'processing' ? `${discoveryRun.pageCount} page${discoveryRun.pageCount === 1 ? '' : 's'} crawled` : 'Crawl queued'}</Typography><Typography variant="caption" color="text.secondary">Pages appear below as they are crawled. Up to {selected.options.pageLimit} pages.</Typography><LinearProgress sx={{ mt: 1 }} /></Box>}
      <Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5} my={2} alignItems={{ sm: 'center' }} className="toolbar-row"><TextField value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search" sx={{ flex: 1 }} InputProps={{ startAdornment: <InputAdornment position="start"><SearchRounded fontSize="small" /></InputAdornment> }} /><Button variant="outlined" startIcon={<CheckCircleRounded />} disabled={!pages.length || Boolean(discoveryRun)} onClick={() => updatePages(pages.map((page) => ({ ...page, included: page.discoveryStatus === 'discovered' })))}>Include all</Button><Button variant="outlined" disabled={!pages.length || Boolean(discoveryRun)} onClick={() => updatePages(pages.map((page) => ({ ...page, included: false })))}>Exclude all</Button><Button variant="contained" startIcon={saving ? <CircularProgress size={16} /> : <SaveRounded />} disabled={!dirty || !selectionKey || saving || isActiveRun(selected.latestRun)} onClick={() => void saveAndIngest()}>Save & ingest</Button></Stack>
        {pages.length ? <PageReviewTable pages={filteredPages} readOnly={Boolean(discoveryRun)} onToggle={(id) => updatePages(pages.map((page) => page.id === id && page.discoveryStatus === 'discovered' ? { ...page, included: !page.included } : page))} onPreview={setPreviewPage} /> : discoveryRun ? <Typography variant="body2" color="text.secondary">Waiting for the first page…</Typography> : <EmptyState icon={<ArticleOutlined />} title="No pages discovered" body="Rediscover this source to look for public pages." />}
     </Paper>}
     <WebsitePagePreviewDialog sourceId={selected?.id ?? ''} page={previewPage} onClose={() => setPreviewPage(null)} />
     <AddWebsiteDialog open={dialogOpen} onClose={() => setDialogOpen(false)} onSubmit={(url, options) => { void addWebsite(url, options); }} existingUrls={websites.map((site) => site.url)} />
   </Stack>;
}

function PageReviewTable({ pages, readOnly, onToggle, onPreview }: { pages: DiscoveredPage[]; readOnly: boolean; onToggle: (id: string) => void; onPreview: (page: DiscoveredPage) => void }) {
  return <><TableContainer className="desktop-table"><Table><TableHead><TableRow><TableCell padding="checkbox">Include</TableCell><TableCell>Page</TableCell><TableCell>Change</TableCell><TableCell>Last modified</TableCell><TableCell align="right">Preview</TableCell></TableRow></TableHead><TableBody>{pages.map((page) => <TableRow key={page.id} hover><TableCell padding="checkbox"><Checkbox checked={page.included} disabled={readOnly || page.discoveryStatus === 'missing'} onChange={() => onToggle(page.id)} inputProps={{ 'aria-label': `Include ${page.title}` }} /></TableCell><TableCell><Typography variant="body2" fontWeight={500}>{page.title}</Typography><Typography variant="caption" color="text.secondary">{page.url}</Typography></TableCell><TableCell><Chip size="small" variant="outlined" label={page.status} color={page.status === 'missing' ? 'error' : page.status === 'new' ? 'success' : 'default'} /></TableCell><TableCell>{formatDate(page.modifiedAt)}</TableCell><TableCell align="right"><Tooltip title={page.previewAvailable ? 'Preview latest scraped content' : 'No scraped content available'}><span><IconButton size="small" disabled={!page.previewAvailable} onClick={() => onPreview(page)} aria-label={`Preview ${page.title}`}><PreviewRounded fontSize="small" /></IconButton></span></Tooltip></TableCell></TableRow>)}</TableBody></Table></TableContainer><Stack className="mobile-cards" spacing={1}>{pages.map((page) => <Paper key={page.id} variant="outlined" className="mobile-source-card"><Stack direction="row" gap={1}><Checkbox checked={page.included} disabled={readOnly || page.discoveryStatus === 'missing'} onChange={() => onToggle(page.id)} inputProps={{ 'aria-label': `Include ${page.title}` }} /><Box sx={{ minWidth: 0, flex: 1 }}><Typography fontWeight={600}>{page.title}</Typography><Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{page.url}</Typography></Box><Chip size="small" label={page.status} /></Stack><Button size="small" startIcon={<PreviewRounded />} disabled={!page.previewAvailable} onClick={() => onPreview(page)}>Preview content</Button></Paper>)}</Stack></>;
}

function WebsitePagePreviewDialog({ sourceId, page, onClose }: { sourceId: string; page: DiscoveredPage | null; onClose: () => void }) {
  const [preview, setPreview] = useState<WebsitePagePreview | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<'readable' | 'raw'>('readable');
  const [attempt, setAttempt] = useState(0);
  const fullScreen = useMediaQuery('(max-width:600px)');

  useEffect(() => {
    if (!page || !sourceId) return;
    const controller = new AbortController();
    setLoading(true);
    setPreview(null);
    setError('');
    setTab('readable');
    void getWebsitePagePreview(sourceId, page.id, controller.signal)
      .then(setPreview)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Could not load scraped content.');
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, page, sourceId]);

  return <Dialog open={Boolean(page)} onClose={onClose} fullWidth maxWidth="lg" fullScreen={fullScreen} aria-labelledby="website-preview-title" PaperProps={{ className: 'preview-dialog' }}>
    <DialogTitle id="website-preview-title">Latest scraped content</DialogTitle>
    <DialogContent dividers className="preview-dialog-body">
      {page && <Stack spacing={2} className="preview-dialog-stack">
        <Box><Typography variant="h6">{preview?.title ?? page.title}</Typography><Typography component="a" href={preview?.url ?? page.url} target="_blank" rel="noreferrer noopener" variant="body2" color="primary" sx={{ overflowWrap: 'anywhere' }}>{preview?.url ?? page.url}</Typography></Box>
        {loading && <Stack alignItems="center" py={8}><CircularProgress aria-label="Loading scraped content" /></Stack>}
        {error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setAttempt((value) => value + 1)}>Retry</Button>}>{error}</Alert>}
        {preview && <>
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} color="text.secondary"><Typography variant="caption">Scraped {formatDate(preview.updatedAt)}</Typography><Typography variant="caption">{formatBytes(preview.contentBytes)}</Typography><Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}>SHA-256 {preview.contentHash}</Typography></Stack>
          {preview.truncated && <Alert severity="info">This preview shows the first 1 MB of the scraped content.</Alert>}
          <Tabs value={tab} onChange={(_, value: 'readable' | 'raw') => setTab(value)} aria-label="Scraped content view"><Tab value="readable" label="Readable" /><Tab value="raw" label="Raw" /></Tabs>
          {preview.markdown ? tab === 'readable'
            ? <Box className="markdown-preview"><Suspense fallback={<Typography variant="body2" color="text.secondary">Rendering preview…</Typography>}><ReactMarkdown components={{ img: () => null, a: ({ children, ...props }) => <a {...props} target="_blank" rel="noreferrer noopener">{children}</a> }}>{preview.markdown}</ReactMarkdown></Suspense></Box>
            : <Box component="pre" className="raw-preview" aria-label="Raw scraped content">{preview.markdown}</Box>
            : <Alert severity="info">The scraped page is empty.</Alert>}
        </>}
      </Stack>}
    </DialogContent>
    <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
  </Dialog>;
}

function KnowledgeBaseDialog({ open, onClose, onSubmit, required }: { open: boolean; onClose: () => void; onSubmit: (name: string) => Promise<void>; required: boolean }) {
  const [name, setName] = useState('');
  useEffect(() => { if (!open) setName(''); }, [open]);
  return <Dialog open={open} onClose={required ? undefined : onClose} fullWidth maxWidth="xs" PaperProps={{ component: 'form', onSubmit: (event: FormEvent) => { event.preventDefault(); if (name.trim()) void onSubmit(name.trim()); } }}><DialogTitle>{required ? 'Create your first knowledge base' : 'New knowledge base'}</DialogTitle><DialogContent><Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>Website sources and their indexed pages belong to a knowledge base.</Typography><TextField autoFocus fullWidth label="Knowledge base name" value={name} onChange={(event) => setName(event.target.value)} inputProps={{ maxLength: 200 }} /></DialogContent><DialogActions>{!required && <Button onClick={onClose}>Cancel</Button>}<Button type="submit" variant="contained" disabled={!name.trim()}>Create</Button></DialogActions></Dialog>;
}

function AddWebsiteDialog({ open, onClose, onSubmit, existingUrls }: { open: boolean; onClose: () => void; onSubmit: (url: string, options: CrawlOptions) => void; existingUrls: string[] }) {
  const [url, setUrl] = useState(''); const [advanced, setAdvanced] = useState(false); const [pageLimit, setPageLimit] = useState(100); const [includePaths, setIncludePaths] = useState(''); const [excludePaths, setExcludePaths] = useState(''); const [error, setError] = useState('');
  useEffect(() => { if (!open) { setUrl(''); setAdvanced(false); setError(''); } }, [open]);
  const submit = (event: FormEvent) => { event.preventDefault(); try { const parsed = new URL(url); if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error(); const normalized = parsed.toString().replace(/\/$/, ''); if (existingUrls.includes(normalized)) { setError('This website is already in the knowledge base.'); return; } if (pageLimit < 1 || pageLimit > 100) { setError('Page limit must be 1–100.'); return; } onSubmit(normalized, { pageLimit, includePaths, excludePaths }); } catch { setError('Enter a valid public HTTP or HTTPS URL.'); } };
  return <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" PaperProps={{ component: 'form', onSubmit: submit }}><DialogTitle>Add a website</DialogTitle><DialogContent><Typography color="text.secondary" variant="body2" sx={{ mb: 2 }}>Paste the public site you want Ragbot to learn from. You can review every discovered page before it is included.</Typography><TextField autoFocus fullWidth label="Website URL" placeholder="https://help.example.com" value={url} onChange={(event) => { setUrl(event.target.value); setError(''); }} error={Boolean(error)} helperText={error || 'Only public HTTP and HTTPS pages can be crawled.'} /><Button sx={{ mt: 1 }} startIcon={<TuneRounded />} onClick={() => setAdvanced((value) => !value)}>{advanced ? 'Hide' : 'Show'} advanced settings</Button>{advanced && <Stack spacing={2} mt={1}><TextField type="number" label="Maximum pages" value={pageLimit} onChange={(event) => setPageLimit(Number(event.target.value))} inputProps={{ min: 1, max: 100 }} /><TextField label="Include paths" placeholder="/docs/*, /help/*" value={includePaths} onChange={(event) => setIncludePaths(event.target.value)} helperText="Optional, comma-separated patterns" /><TextField label="Exclude paths" placeholder="/blog/*, /legal/*" value={excludePaths} onChange={(event) => setExcludePaths(event.target.value)} helperText="Optional, comma-separated patterns" /></Stack>}</DialogContent><DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="contained" disabled={!url.trim()}>Add and crawl</Button></DialogActions></Dialog>;
}

function Chatbots({ knowledgeBases, knowledgeBaseId, notify }: { knowledgeBases: KnowledgeBase[]; knowledgeBaseId: string; notify: (message: string) => void }) {
  const [chatbots, setChatbots] = useState<Chatbot[]>([]);
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<Chatbot | null>(null);
  const [createdId, setCreatedId] = useState('');
  const [deployFor, setDeployFor] = useState<Chatbot | null>(null);

  const reload = useCallback(async (signal?: AbortSignal) => {
    try {
      const [bots, deployments] = await Promise.all([listChatbots(signal), listDeployments(signal)]);
      setChatbots(bots);
      setDeployments(deployments);
      setError('');
    } catch (reason) {
      if (reason instanceof DOMException && reason.name === 'AbortError') return;
      setError(reason instanceof Error ? reason.message : 'Could not load chatbots.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void reload(controller.signal);
    return () => controller.abort();
  }, [reload]);

  const openCreate = () => { setEditing(null); setDialogOpen(true); };
  const openEdit = (chatbot: Chatbot) => { setEditing(chatbot); setDialogOpen(true); };

  const save = async (input: ChatbotInput) => {
    try {
      const saved = editing ? await updateChatbot(editing.id, input) : await createChatbot(input);
      setDialogOpen(false);
      setCreatedId(saved.id);
      notify(editing ? 'Chatbot updated.' : 'Chatbot created.');
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the chatbot.');
    }
  };

  const deploy = async (input: { name: string; allowedOrigins: string[] }) => {
    if (!deployFor) return;
    try {
      const existing = deployments.find((item) => item.chatbotId === deployFor.id);
      const deployment = existing
        ? await updateDeployment(existing.id, input)
        : await createDeployment({ chatbotId: deployFor.id, ...input });
      setDeployFor(null);
      setCreatedId('');
      notify(existing ? 'Deployment origins updated.' : `Deployed. Public key starts ${deployment.publicKey.slice(0, 6)}…`);
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the deployment.');
    }
  };

  const knowledgeBaseName = (id: string | null) => knowledgeBases.find((item) => item.id === id)?.name ?? 'No knowledge base';
  const deploymentFor = (chatbotId: string) => deployments.find((item) => item.chatbotId === chatbotId);
  const createdChatbot = chatbots.find((item) => item.id === createdId) ?? null;

  const copyChatbotLink = async (deployment: Deployment) => {
    try {
      const theme = chatbots.find((bot) => bot.id === deployment.chatbotId)?.configuration.theme ?? 'light';
      await navigator.clipboard.writeText(buildWidgetLink(deployment.publicKey, theme));
      notify('Chatbot link copied.');
    } catch {
      setError('Could not copy the chatbot link. Open it and copy the address from the browser.');
    }
  };

  const copyEmbedCode = async (deployment: Deployment) => {
    try {
      const theme = chatbots.find((bot) => bot.id === deployment.chatbotId)?.configuration.theme ?? 'light';
      await navigator.clipboard.writeText(buildWidgetEmbedCode(deployment.publicKey, theme));
      notify('Embed code copied. Add it before the closing body tag on your website.');
    } catch {
      setError('Could not copy the embed code. Check browser clipboard permissions.');
    }
  };

  return (
    <Stack spacing={3}>
      <div className="notice">
        <Alert severity="info" variant="outlined">Each chatbot answers from one knowledge base and can hold one website deployment.</Alert>
        <Button variant="contained" startIcon={<AddRounded />} onClick={openCreate} disabled={!knowledgeBases.length}>New chatbot</Button>
      </div>
      {!knowledgeBases.length && <Alert severity="warning">Create a knowledge base first; a chatbot cannot exist without one.</Alert>}
      {error && <Alert severity="warning" onClose={() => setError('')}>{error}</Alert>}
      {createdChatbot && (
        <Alert
          severity="success"
          action={
            <Stack direction="row" gap={1}>
              <Button color="inherit" size="small" onClick={() => openEdit(createdChatbot)}>Configure</Button>
              <Button color="inherit" size="small" onClick={() => setDeployFor(createdChatbot)} disabled={Boolean(deploymentFor(createdChatbot.id))}>Deploy</Button>
            </Stack>
          }
        >
          {createdChatbot.name} is ready to configure and deploy.
        </Alert>
      )}
      <Paper variant="outlined" className="content-card">
        <div className="summary-head" style={{ marginBottom: 16 }}>
          <Typography variant="h6">Chatbots</Typography>
          <span className="summary-count">{chatbots.length}</span>
          {loading && <CircularProgress size={14} />}
        </div>
        {chatbots.length ? (
          <Stack spacing={1}>
            {chatbots.map((chatbot) => {
              const deployment = deploymentFor(chatbot.id);
              return (
                <Paper key={chatbot.id} variant="outlined" className="source-row static">
                  <span className="source-icon"><SmartToyOutlined /></span>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <div className="source-title">{chatbot.name}</div>
                    <div className="source-url">{chatbot.description || chatbot.configuration.welcomeMessage}</div>
                  </Box>
                  <span className="source-meta">
                    <span>{knowledgeBaseName(chatbot.knowledgeBaseId)}</span>
                    <span>{deployment ? deployment.allowedOrigins.join(' · ') || 'no origin set' : 'Not deployed'}</span>
                    <span className={`status ${deployment ? 'status--ready' : 'status--busy'}`}><span className="status-dot" aria-hidden="true" />{deployment ? 'Live' : 'Draft'}</span>
                  </span>
                  <div className="row-actions">
                    {deployment && (
                      <>
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<OpenInNewRounded />}
                          component="a"
                          href={buildWidgetLink(deployment.publicKey, chatbot.configuration.theme)}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open chatbot
                        </Button>
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<ContentCopyRounded />}
                          onClick={() => void copyChatbotLink(deployment)}
                        >
                          Copy link
                        </Button>
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<ContentCopyRounded />}
                          onClick={() => void copyEmbedCode(deployment)}
                        >
                          Copy embed code
                        </Button>
                      </>
                    )}
                    <Button size="small" variant="outlined" startIcon={<TuneRounded />} onClick={() => openEdit(chatbot)}>Configure</Button>
                    <Button size="small" variant="outlined" startIcon={deployment ? <TuneRounded /> : <RocketLaunchOutlined />} onClick={() => setDeployFor(chatbot)}>{deployment ? 'Edit origins' : 'Deploy'}</Button>
                  </div>
                </Paper>
              );
            })}
          </Stack>
        ) : (
          <EmptyState
            icon={<SmartToyOutlined />}
            title="No chatbots yet"
            body="Create one to bind a knowledge base to a website deployment."
            action={<Button variant="contained" onClick={openCreate} disabled={!knowledgeBases.length}>New chatbot</Button>}
          />
        )}
      </Paper>
      <ChatbotDialog open={dialogOpen} chatbot={editing} knowledgeBases={knowledgeBases} defaultKnowledgeBaseId={knowledgeBaseId} onClose={() => setDialogOpen(false)} onSubmit={save} />
      <DeployDialog open={Boolean(deployFor)} chatbot={deployFor} deployment={deployFor ? deploymentFor(deployFor.id) ?? null : null} onClose={() => setDeployFor(null)} onSubmit={deploy} />
    </Stack>
  );
}

function ChatbotDialog({ open, chatbot, knowledgeBases, defaultKnowledgeBaseId, onClose, onSubmit }: { open: boolean; chatbot: Chatbot | null; knowledgeBases: KnowledgeBase[]; defaultKnowledgeBaseId: string; onClose: () => void; onSubmit: (input: ChatbotInput) => Promise<void> }) {
  const [name, setName] = useState('');
  const [knowledgeBase, setKnowledgeBase] = useState('');
  const [description, setDescription] = useState('');
  const [advanced, setAdvanced] = useState(false);
  const [configuration, setConfiguration] = useState<ChatbotConfiguration>(defaultChatbotConfiguration);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(chatbot?.name ?? '');
    setKnowledgeBase(chatbot?.knowledgeBaseId ?? defaultKnowledgeBaseId ?? '');
    setDescription(chatbot?.description ?? '');
    setConfiguration(chatbot?.configuration ?? defaultChatbotConfiguration);
    setAdvanced(false);
    setError('');
    setSaving(false);
  }, [open, chatbot, defaultKnowledgeBaseId]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) { setError('Give the chatbot a name.'); return; }
    if (!knowledgeBase) { setError('Choose a knowledge base.'); return; }
    if (configuration.temperature < 0 || configuration.temperature > 2) { setError('Temperature must be between 0 and 2.'); return; }
    if (configuration.maxOutputTokens < 1 || configuration.maxOutputTokens > 2048) { setError('Token limit must be between 1 and 2048.'); return; }
    setSaving(true);
    setError('');
    try {
      await onSubmit({ name: name.trim(), knowledgeBaseId: knowledgeBase, description: description.trim(), configuration });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" PaperProps={{ component: 'form', onSubmit: (event: FormEvent) => { void submit(event); } }}>
      <DialogTitle>{chatbot ? 'Configure chatbot' : 'New chatbot'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} mt={1}>
          <TextField autoFocus fullWidth label="Chatbot name" value={name} onChange={(event) => { setName(event.target.value); setError(''); }} inputProps={{ maxLength: 200 }} />
          <TextField select fullWidth label="Knowledge base" value={knowledgeBase} onChange={(event) => { setKnowledgeBase(event.target.value); setError(''); }}>
            {knowledgeBases.map((item) => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}
          </TextField>
          <TextField fullWidth multiline minRows={2} label="Description (optional)" value={description} onChange={(event) => setDescription(event.target.value)} inputProps={{ maxLength: 5000 }} />
          <TextField select fullWidth label="Widget theme" value={configuration.theme} onChange={(event) => setConfiguration((current) => ({ ...current, theme: event.target.value as ChatbotConfiguration['theme'] }))}>
            <MenuItem value="light">Light</MenuItem>
            <MenuItem value="dark">Dark</MenuItem>
          </TextField>
          <Button sx={{ alignSelf: 'flex-start' }} startIcon={<TuneRounded />} onClick={() => setAdvanced((value) => !value)}>{advanced ? 'Hide' : 'Show'} advanced settings</Button>
          {advanced && (
            <Stack spacing={2}>
              <TextField fullWidth multiline minRows={2} label="Welcome message" value={configuration.welcomeMessage} onChange={(event) => setConfiguration((current) => ({ ...current, welcomeMessage: event.target.value }))} inputProps={{ maxLength: 2000 }} />
              <TextField fullWidth multiline minRows={2} label="Fallback message" value={configuration.fallbackMessage} onChange={(event) => setConfiguration((current) => ({ ...current, fallbackMessage: event.target.value }))} inputProps={{ maxLength: 2000 }} />
              <Stack direction="row" gap={2}>
                <TextField type="number" label="Temperature" value={configuration.temperature} onChange={(event) => setConfiguration((current) => ({ ...current, temperature: Number(event.target.value) }))} inputProps={{ min: 0, max: 2, step: 0.1 }} helperText="0 is literal, 2 is loose" />
                <TextField type="number" label="Token limit" value={configuration.maxOutputTokens} onChange={(event) => setConfiguration((current) => ({ ...current, maxOutputTokens: Number(event.target.value) }))} inputProps={{ min: 1, max: 2048 }} helperText="Maximum answer length" />
              </Stack>
            </Stack>
          )}
          {error && <Alert severity="warning">{error}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="contained" disabled={saving || !name.trim() || !knowledgeBase}>{chatbot ? 'Save changes' : 'Create chatbot'}</Button>
      </DialogActions>
    </Dialog>
  );
}

function DeployDialog({ open, chatbot, deployment, onClose, onSubmit }: { open: boolean; chatbot: Chatbot | null; deployment: Deployment | null; onClose: () => void; onSubmit: (input: { name: string; allowedOrigins: string[] }) => Promise<void> }) {
  const [name, setName] = useState('');
  const [origins, setOrigins] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(deployment?.name ?? chatbot?.name ?? '');
    setOrigins(deployment?.allowedOrigins.join('\n') ?? '');
    setError('');
    setSaving(false);
  }, [open, chatbot, deployment]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const list = origins.split(/[\n,]/).map((value) => value.trim()).filter(Boolean);
    if (!list.length) { setError('Add at least one allowed website origin.'); return; }
    for (const origin of list) {
      try {
        const parsed = new URL(origin);
        if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password || (parsed.pathname !== '/' && parsed.pathname !== '') || parsed.search || parsed.hash) throw new Error();
      } catch {
        setError(`"${origin}" must be a bare origin, like https://worldtvgo.com`);
        return;
      }
    }
    setSaving(true);
    setError('');
    try {
      await onSubmit({ name: name.trim() || chatbot?.name || 'Website deployment', allowedOrigins: list });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" PaperProps={{ component: 'form', onSubmit: (event: FormEvent) => { void submit(event); } }}>
      <DialogTitle>{deployment ? 'Edit deployment origins' : `Deploy ${chatbot?.name ?? 'chatbot'}`}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>The widget only answers on the origins listed here. A deployment issues one public key.</Typography>
        <Stack spacing={2}>
          <TextField fullWidth label="Deployment name" value={name} onChange={(event) => setName(event.target.value)} inputProps={{ maxLength: 200 }} />
          <TextField fullWidth multiline minRows={3} label="Allowed origins" placeholder="https://worldtvgo.com" value={origins} onChange={(event) => { setOrigins(event.target.value); setError(''); }} helperText="One origin per line, no paths" />
          {error && <Alert severity="warning">{error}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="contained" disabled={saving}>{deployment ? 'Save origins' : 'Deploy'}</Button>
      </DialogActions>
    </Dialog>
  );
}

function Documents({ knowledgeBaseId, state, setState, notify }: { knowledgeBaseId: string; state: DashboardState; setState: React.Dispatch<React.SetStateAction<DashboardState>>; notify: (message: string) => void }) {
  const [pdfOpen, setPdfOpen] = useState(false); const [textOpen, setTextOpen] = useState(false); const [search, setSearch] = useState(''); const [filter, setFilter] = useState<'all' | 'pdf' | 'text'>('all'); const [pendingPdfs, setPendingPdfs] = useState<File[]>([]); const [dropping, setDropping] = useState(false); const [previewDoc, setPreviewDoc] = useState<DocumentSource | null>(null); const [uploading, setUploading] = useState(false);
  const hasProcessingText = state.documents.some((document) => document.status === 'processing');
  useEffect(() => {
    if (!knowledgeBaseId || !hasProcessingText) return;
    const refresh = () => {
      if (document.hidden) return;
      void listTextDocuments(knowledgeBaseId)
        .then((documents) => setState((current) => ({ ...current, documents })))
        .catch(() => undefined);
    };
    const timer = window.setInterval(refresh, 3000);
    const onVisibility = () => { if (!document.hidden) refresh(); };
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [hasProcessingText, knowledgeBaseId, setState]);
  const openPdfs = (files: File[]) => { setPendingPdfs(files); setPdfOpen(true); };
  const filtered = state.documents.filter((doc) => (filter === 'all' || doc.kind === filter) && doc.title.toLowerCase().includes(search.toLowerCase()));
  const addPdfs = async (files: File[]) => {
    if (!knowledgeBaseId) { notify('Choose a knowledge base first.'); return; }
    const duplicates = files.filter((file) => state.documents.some((doc) => doc.kind === 'pdf' && doc.fileName === file.name && doc.size === file.size));
    const valid = files.filter((file) => (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) && file.size <= 20 * 1024 * 1024 && !duplicates.includes(file));
    if (!valid.length) { notify(duplicates.length ? 'Those PDFs are already in the knowledge base.' : 'Choose PDF files up to 20 MB.'); return; }
    setUploading(true);
    const added: DocumentSource[] = []; const failures: string[] = [];
    for (const file of valid) {
      try {
        added.push(await uploadPdfDocument(knowledgeBaseId, file));
      } catch (error) {
        failures.push(`${file.name}: ${error instanceof Error ? error.message : 'Upload failed.'}`);
      }
    }
    setUploading(false);
    if (added.length) {
      setState((current) => ({ ...current, documents: [...added, ...current.documents.filter((item) => !added.some((source) => source.id === item.id))] }));
      setPdfOpen(false);
      setPendingPdfs([]);
    }
    if (failures.length && added.length) notify(`${added.length} PDF${added.length === 1 ? '' : 's'} added. ${failures[0]}`);
    else if (failures.length) notify(failures[0]);
    else notify(`${added.length} PDF${added.length === 1 ? '' : 's'} added for processing.`);
  };
  const addText = async (title: string, content: string) => {
    if (!knowledgeBaseId) { notify('Choose a knowledge base first.'); return; }
    try {
      const source = await createTextDocument(knowledgeBaseId, title, content);
      setState((current) => ({ ...current, documents: [source, ...current.documents.filter((item) => item.id !== source.id)] }));
      setTextOpen(false);
      notify('Text source is being indexed.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not add the text source.');
    }
  };
  const remove = async (doc: DocumentSource) => {
    if (!window.confirm(`Remove “${doc.title}” from this knowledge base?`)) return;
    try {
      await deleteTextDocument(doc.id);
      setState((current) => ({ ...current, documents: current.documents.filter((item) => item.id !== doc.id) }));
      notify('Source removed.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not remove the source.');
    }
  };
  const reingest = async (doc: DocumentSource) => {
    try {
      await reingestDocument(doc.id);
      setState((current) => ({ ...current, documents: current.documents.map((item) => item.id === doc.id ? { ...item, status: 'processing', processingError: undefined } : item) }));
      notify('Source queued for re-ingestion.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not re-ingest the source.');
    }
  };
  return <Stack spacing={3}>
    <div className="notice"><Alert severity="info" variant="outlined">Pasted text and PDFs are chunked and embedded in the selected knowledge base.</Alert><Stack direction="row" gap={1}><Button variant="outlined" startIcon={<ArticleOutlined />} onClick={() => setTextOpen(true)} disabled={!knowledgeBaseId}>Add text</Button><Button variant="contained" startIcon={<CloudUploadOutlined />} onClick={() => setPdfOpen(true)} disabled={!knowledgeBaseId}>Upload PDF</Button></Stack></div>
    <div className={`dropzone ${dropping ? 'dragging' : ''}`} onDragOver={(event) => { event.preventDefault(); setDropping(true); }} onDragLeave={() => setDropping(false)} onDrop={(event) => { event.preventDefault(); setDropping(false); const files = Array.from(event.dataTransfer.files).filter((file) => file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')); if (files.length) openPdfs(files); else notify('Drop PDF files up to 20 MB.'); }}>
      <CloudUploadOutlined />
      <span className="dropzone-title">Drop PDFs to add them</span>
      <span className="dropzone-hint">PDF only, up to 20 MB each</span>
      <Button component="label" size="small" variant="outlined">Choose PDFs<input hidden multiple type="file" accept="application/pdf,.pdf" onChange={(event) => { const files = Array.from(event.target.files ?? []); event.target.value = ''; if (files.length) openPdfs(files); }} /></Button>
    </div>
    <Paper variant="outlined" className="content-card"><Stack direction={{ xs: 'column', md: 'row' }} gap={1.5} justifyContent="space-between" mb={2}><Box><Typography variant="h6">Sources</Typography><Typography variant="body2" color="text.secondary">{state.documents.length} knowledge source{state.documents.length === 1 ? '' : 's'}</Typography></Box><Stack direction="row" gap={1}><TextField value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search" InputProps={{ startAdornment: <InputAdornment position="start"><SearchRounded fontSize="small" /></InputAdornment> }} /><Select size="small" value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}><MenuItem value="all">All types</MenuItem><MenuItem value="pdf">PDFs</MenuItem><MenuItem value="text">Text</MenuItem></Select></Stack></Stack>
      {filtered.length ? <Stack spacing={1}>{filtered.map((doc) => <Paper key={doc.id} variant="outlined" className="source-row static"><span className="source-icon">{doc.kind === 'pdf' ? <DescriptionOutlined /> : <ArticleOutlined />}</span><Box sx={{ flex: 1, minWidth: 0 }}><div className="source-title">{doc.title}</div><div className="source-url">{doc.kind === 'pdf' ? `${doc.fileName} · ${formatBytes(doc.size)}${doc.pageCount ? ` · ${doc.pageCount} page${doc.pageCount === 1 ? '' : 's'}` : ''}` : `${doc.size?.toLocaleString() ?? doc.content.length.toLocaleString()} characters · pasted text`}</div>{doc.processingError && <div className="source-url" role="status">{doc.processingError}</div>}</Box><span className="source-meta"><span>{formatDate(doc.updatedAt)}</span><StatusChip status={doc.status} /></span><Tooltip title={doc.status === 'ready' ? 'Preview extracted text' : 'Available after processing'}><span><IconButton disabled={doc.status !== 'ready'} onClick={() => setPreviewDoc(doc)} aria-label={`Preview ${doc.title}`}><PreviewRounded fontSize="small" /></IconButton></span></Tooltip><Tooltip title="Re-ingest source"><span><IconButton disabled={doc.status === 'processing'} onClick={() => void reingest(doc)} aria-label={`Re-ingest ${doc.title}`}><RefreshRounded fontSize="small" /></IconButton></span></Tooltip><Tooltip title="Remove source"><IconButton onClick={() => void remove(doc)} aria-label={`Remove ${doc.title}`}><DeleteOutlineRounded /></IconButton></Tooltip></Paper>)}</Stack> : <EmptyState icon={<DescriptionOutlined />} title="No sources found" body={state.documents.length ? 'Try a different search or filter.' : 'Upload a PDF or add written guidance to get started.'} />}
    </Paper><PdfDialog open={pdfOpen} initialFiles={pendingPdfs} uploading={uploading} onClose={() => { if (!uploading) { setPdfOpen(false); setPendingPdfs([]); } }} onSubmit={(files) => void addPdfs(files)} /><TextDialog open={textOpen} onClose={() => setTextOpen(false)} onSubmit={addText} /><DocumentPreviewDialog document={previewDoc} onClose={() => setPreviewDoc(null)} />
  </Stack>;
}

function DocumentPreviewDialog({ document, onClose }: { document: DocumentSource | null; onClose: () => void }) {
  const [preview, setPreview] = useState<DocumentPreview | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<'readable' | 'raw'>('readable');
  const [attempt, setAttempt] = useState(0);
  const fullScreen = useMediaQuery('(max-width:600px)');

  useEffect(() => {
    if (!document) return;
    const controller = new AbortController();
    setLoading(true);
    setPreview(null);
    setError('');
    setTab('readable');
    void getDocumentPreview(document.id, controller.signal)
      .then(setPreview)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Could not load the extracted text.');
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, document]);

  return <Dialog open={Boolean(document)} onClose={onClose} fullWidth maxWidth="lg" fullScreen={fullScreen} aria-labelledby="document-preview-title" PaperProps={{ className: 'preview-dialog' }}>
    <DialogTitle id="document-preview-title">Extracted content</DialogTitle>
    <DialogContent dividers className="preview-dialog-body">
      {document && <Stack spacing={2} className="preview-dialog-stack">
        <Box><Typography variant="h6">{preview?.title ?? document.title}</Typography><Typography variant="body2" color="text.secondary">{document.kind === 'pdf' ? document.fileName : 'Pasted text'}</Typography></Box>
        {loading && <Stack alignItems="center" py={8}><CircularProgress aria-label="Loading extracted content" /></Stack>}
        {error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setAttempt((value) => value + 1)}>Retry</Button>}>{error}</Alert>}
        {preview && <>
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} color="text.secondary"><Typography variant="caption">Processed {formatDate(preview.updatedAt)}</Typography><Typography variant="caption">{formatBytes(preview.contentBytes)}</Typography>{preview.pageCount && <Typography variant="caption">{preview.pageCount} page{preview.pageCount === 1 ? '' : 's'}</Typography>}</Stack>
          {preview.truncated && <Alert severity="info">This preview shows the first 1 MB of the extracted text.</Alert>}
          <Tabs value={tab} onChange={(_, value: 'readable' | 'raw') => setTab(value)} aria-label="Extracted content view"><Tab value="readable" label="Readable" /><Tab value="raw" label="Raw" /></Tabs>
          {preview.markdown ? tab === 'readable'
            ? <Box className="markdown-preview"><Suspense fallback={<Typography variant="body2" color="text.secondary">Rendering preview…</Typography>}><ReactMarkdown components={{ img: () => null, a: ({ children, ...props }) => <a {...props} target="_blank" rel="noreferrer noopener">{children}</a> }}>{preview.markdown}</ReactMarkdown></Suspense></Box>
            : <Box component="pre" className="raw-preview" aria-label="Raw extracted content">{preview.markdown}</Box>
            : <Alert severity="info">The extracted content is empty.</Alert>}
        </>}
      </Stack>}
    </DialogContent>
    <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
  </Dialog>;
}

function PdfDialog({ open, onClose, onSubmit, initialFiles = [], uploading = false }: { open: boolean; onClose: () => void; onSubmit: (files: File[]) => void; initialFiles?: File[]; uploading?: boolean }) {
  const [files, setFiles] = useState<File[]>([]); const [dragging, setDragging] = useState(false);
  useEffect(() => { setFiles(open ? initialFiles : []); }, [open, initialFiles]);
  const choose = (event: ChangeEvent<HTMLInputElement>) => setFiles(Array.from(event.target.files ?? []));
  return <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm"><DialogTitle>Upload PDF documents</DialogTitle><DialogContent><Box className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); setFiles(Array.from(event.dataTransfer.files)); }}><CloudUploadOutlined /><span className="dropzone-title">Drop PDFs here</span><span className="dropzone-hint">or choose files from your computer</span><Button component="label" size="small" variant="outlined">Choose PDFs<input hidden multiple type="file" accept="application/pdf,.pdf" onChange={choose} /></Button><span className="dropzone-hint">PDF only, up to 20 MB each</span></Box>{files.length > 0 && <Stack spacing={1} mt={2}>{files.map((file) => <Paper key={`${file.name}-${file.size}`} variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" alignItems="center" gap={1}><DescriptionOutlined color="primary" /><Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="body2" noWrap>{file.name}</Typography><Typography variant="caption" color={file.size > 20 * 1024 * 1024 ? 'error' : 'text.secondary'}>{formatBytes(file.size)}</Typography></Box></Stack></Paper>)}</Stack>}</DialogContent><DialogActions><Button disabled={uploading} onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!files.length || uploading} onClick={() => onSubmit(files)}>{uploading ? 'Uploading…' : `Add ${files.length || ''} PDF${files.length === 1 ? '' : 's'}`}</Button></DialogActions></Dialog>;
}

function TextDialog({ open, onClose, onSubmit }: { open: boolean; onClose: () => void; onSubmit: (title: string, content: string) => void }) {
  const [title, setTitle] = useState(''); const [content, setContent] = useState('');
  useEffect(() => { if (!open) { setTitle(''); setContent(''); } }, [open]);
  return <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" PaperProps={{ component: 'form', onSubmit: (event: FormEvent) => { event.preventDefault(); if (title.trim() && content.trim()) onSubmit(title.trim(), content.trim()); } }}><DialogTitle>Add written guidance</DialogTitle><DialogContent><Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>Paste policies, FAQs, brand voice, or other context Ragbot should use.</Typography><Stack spacing={2}><TextField autoFocus label="Source title" value={title} onChange={(event) => setTitle(event.target.value)} inputProps={{ maxLength: 100 }} /><TextField multiline minRows={8} label="Content" value={content} onChange={(event) => setContent(event.target.value)} inputProps={{ maxLength: 20000 }} helperText={`${content.length.toLocaleString()} / 20,000 characters`} /></Stack></DialogContent><DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" type="submit" disabled={!title.trim() || content.trim().length < 20}>Add to knowledge</Button></DialogActions></Dialog>;
}

function EmptyState({ icon, title, body, action }: { icon: ReactNode; title: string; body: string; action?: ReactNode }) {
  return <Box className="empty-state"><Box className="empty-icon">{icon}</Box><Typography variant="h6">{title}</Typography><Typography variant="body2" color="text.secondary">{body}</Typography>{action}</Box>;
}

export default App;
