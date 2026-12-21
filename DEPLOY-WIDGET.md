# Deploying the Ragbot widget

## Build and host

1. Set `VITE_API_BASE_URL` to the public HTTPS API origin if the API is not served from the widget host. Set `VITE_WIDGET_BASE_URL` to the public widget directory URL (for example, `https://chat.example.com/widget/`) if the dashboard and widget use different hosts. These are build-time settings.
2. Run `npm run build --workspace @ragbot/chat-widget` and `npm run build --workspace @ragbot/dashboard`.
3. Serve the **entire** `apps/chat-widget/dist/` directory at `/widget/`. Keep `embed.js` and `assets/` together. Configure `/widget/` to serve `index.html` and `/widget/embed.js` as JavaScript.
4. Serve the dashboard build and API over HTTPS. Route `/api/` to the backend if the widget and API share a host. If the widget host differs from the visitor website, the widget host must allow cross-origin loading of `embed.js` and its JavaScript imports (for example, `Access-Control-Allow-Origin: *` for public static widget assets).
5. In the dashboard deployment, add the **visitor website origin** to Allowed origins. Use **Edit origins** for an existing deployment. Add each actual origin separately, such as `https://example.com` and `https://www.example.com`. The browser sends that website origin to the chat API when using the script embed.

## Embed on a website

In **Chatbots**, use **Copy embed code** for the deployment and paste the snippet before `</body>` on the allowed website. It has this shape:

```html
<script type="module" src="https://chat.example.com/widget/embed.js" data-ragbot-key="PUBLIC_KEY" data-ragbot-theme="dark"></script>
```

The script renders one floating widget in a Shadow DOM, so the host site's styles do not change the chat. `data-ragbot-theme` is `light` or `dark`. If the API is on a different host and `VITE_API_BASE_URL` was not set during the widget build, add `data-ragbot-api="https://api.example.com"` to the script. Allow the visitor website origin through the API deployment's Allowed origins.

For a Flutter WebView, load `https://chat.example.com/widget/?bot=PUBLIC_KEY&view=webview&theme=dark` instead of using the embed script. The WebView URL opens the full-screen chat. Because its API requests originate from the **widget host**, include that host origin in the deployment's Allowed origins for this mode.

## Launch check

- Open the visitor website on desktop and mobile. Confirm the launcher, mascot, and chat panel render without changing the host page's styles.
- Send a real question and confirm the reply streams and completes. A local greeting alone does not verify the API connection.
- Confirm the browser network panel has no failed widget assets, CORS errors, or blocked chat requests.
- Open the Flutter URL separately if using WebView and confirm the chat fills the screen.
