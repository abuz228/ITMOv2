import React, { useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Alert, Badge, Button, Container, MantineProvider, Paper, Stack,
  Text, Textarea, TextInput, Title, createTheme,
} from '@mantine/core';
import '@mantine/core/styles.css';
import './styles.css';

const theme = createTheme({
  primaryColor: 'violet',
  primaryShade: 8,
  defaultRadius: 'md',
  fontFamily: 'system-ui, sans-serif',
});

const failure = 'Не удалось проверить заявку. Попробуйте ещё раз.';
const percent = new Intl.NumberFormat('ru-RU', {
  style: 'percent',
  maximumFractionDigits: 1,
});

function App() {
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [titleError, setTitleError] = useState('');
  const [outcome, setOutcome] = useState({ kind: 'idle' });
  const titleField = useRef(null);
  const inFlight = useRef(false);
  const pending = outcome.kind === 'pending';

  async function classify(event) {
    event.preventDefault();
    if (inFlight.current) return;

    if (!title.trim()) {
      setTitleError('Введите заголовок заявки');
      setOutcome({ kind: 'idle' });
      titleField.current.focus();
      return;
    }

    inFlight.current = true;
    setOutcome({ kind: 'pending' });
    try {
      const response = await fetch('/api/classify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: title.trim(), body: body.trim() }),
      });
      const data = await response.json();
      if (!response.ok) {
        setOutcome({ kind: 'error', message: data.message || failure });
        return;
      }

      setOutcome(data.output
        ? { kind: 'success', result: data.output }
        : { kind: 'empty' });
    } catch {
      setOutcome({ kind: 'error', message: failure });
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <>
      <header className="top-bar">
        <Text fw={700}>Issue Labeler</Text>
      </header>
      <Container component="main" size="md" className="page">
        <Stack gap="xl">
          <div>
            <Title order={1}>Проверка метки GitHub Issue</Title>
            <Text className="intro" mt="sm">
              Введите данные заявки, чтобы узнать, какую метку предложит классификатор.
            </Text>
          </div>
          <Paper withBorder className="form-card">
            <form onSubmit={classify} noValidate aria-busy={pending}>
              <Stack gap="lg">
                <TextInput
                  ref={titleField}
                  label="Заголовок заявки"
                  required
                  autoComplete="off"
                  maxLength={200}
                  value={title}
                  error={titleError}
                  readOnly={pending}
                  onChange={(event) => {
                    setTitle(event.currentTarget.value);
                    if (titleError) setTitleError('');
                    setOutcome({ kind: 'idle' });
                  }}
                  size="md"
                />
                <Textarea
                  label="Описание заявки"
                  maxLength={5000}
                  minRows={4}
                  autosize
                  value={body}
                  readOnly={pending}
                  onChange={(event) => {
                    setBody(event.currentTarget.value);
                    setOutcome({ kind: 'idle' });
                  }}
                  size="md"
                />
                <Button type="submit" size="md" fullWidth disabled={pending}>
                  {pending ? 'Определяем метку…' : 'Определить метку'}
                </Button>
              </Stack>
            </form>
          </Paper>
          <div aria-live="polite">
            {pending && <Text>Определяем метку…</Text>}
            {outcome.kind === 'success' && (
              <Paper withBorder className="result-card">
                <Title order={2} size="h3">Рекомендуемая метка</Title>
                <Badge mt="xs" size="lg" autoContrast>
                  {outcome.result.type}
                </Badge>
                <Text mt="sm">Уверенность модели — {percent.format(outcome.result.confidence)}</Text>
              </Paper>
            )}
            {outcome.kind === 'empty' && (
              <Alert color="gray" title="Классификатор не вернул метку">
                Проверьте данные заявки и попробуйте ещё раз.
              </Alert>
            )}
            {outcome.kind === 'error' && <Alert color="red">{outcome.message}</Alert>}
          </div>
        </Stack>
      </Container>
    </>
  );
}

createRoot(document.getElementById('root')).render(
  <MantineProvider theme={theme}>
    <App />
  </MantineProvider>,
);
