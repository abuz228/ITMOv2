import express from 'express';
import { fileURLToPath } from 'node:url';

const app = express();
const knownTypes = new Set(['bug', 'task', 'feature', 'needs-triage']);
const unavailable = 'Не удалось проверить заявку. Попробуйте ещё раз.';
const { N8N_WEBHOOK_URL, N8N_WEBHOOK_KEY } = process.env;

app.disable('x-powered-by');
app.post('/api/classify', express.json({ limit: '32kb' }), async (req, res) => {
  const { title, body = '' } = req.body ?? {};
  if (typeof title !== 'string' || !title.trim() || title.length > 200 ||
      typeof body !== 'string' || body.length > 5000) {
    return res.status(400).json({ message: 'Проверьте заголовок и описание заявки.' });
  }

  if (!N8N_WEBHOOK_URL || !N8N_WEBHOOK_KEY) {
    return res.status(503).json({ message: 'Подключение к n8n ещё не настроено.' });
  }

  try {
    const response = await fetch(N8N_WEBHOOK_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Webhook-Key': N8N_WEBHOOK_KEY },
      body: JSON.stringify({ title: title.trim(), body: body.trim() }),
      signal: AbortSignal.timeout(30_000),
      redirect: 'error',
    });
    if (!response.ok) return res.status(502).json({ message: unavailable });

    const responseText = await response.text();
    const result = responseText.trim() ? JSON.parse(responseText)?.output : null;
    if (result == null || (typeof result === 'object' && Object.keys(result).length === 0)) {
      return res.json({ output: null });
    }

    const { type, confidence } = result;
    if (!knownTypes.has(type) || !Number.isFinite(confidence) || confidence < 0 || confidence > 1) {
      return res.status(502).json({ message: unavailable });
    }

    res.json({
      output: { type: confidence < 0.8 ? 'needs-triage' : type, confidence },
    });
  } catch {
    res.status(502).json({ message: unavailable });
  }
});

app.use('/api', (_req, res) => res.status(404).json({ message: 'Запрос не найден.' }));

app.use(express.static(fileURLToPath(new URL('./dist', import.meta.url))));

app.listen(Number(process.env.PORT ?? 5173), '127.0.0.1', () => {
  console.log(`Issue Labeler: http://127.0.0.1:${process.env.PORT ?? 5173}`);
});
