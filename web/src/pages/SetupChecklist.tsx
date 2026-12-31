import { Anchor, Card, Group, Progress, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconCheck, IconCircleDashed } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { useAuth } from '../auth/AuthProvider';
import { api } from '../lib/api';

interface Item {
  key: 'clinic' | 'vat' | 'doctors' | 'services' | 'users' | 'backup';
  done: boolean;
  link: string;
}

/** The admin's first-day checklist (1.0): shown until everything is set up. */
export function SetupChecklist() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const q = useQuery({
    queryKey: ['system', 'setup'],
    queryFn: () => api<{ items: Item[] }>('/system/setup'),
    enabled: can('settings.manage'),
  });
  const items = q.data?.items ?? [];
  const done = items.filter((i) => i.done).length;
  if (!items.length || done === items.length) return null;
  return (
    <Card data-testid="setup-checklist">
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={3}>{t('setup.title')}</Title>
          <Text size="sm" c="dimmed">
            {t('setup.progress', { done, total: items.length })}
          </Text>
        </Group>
        <Progress value={(done / items.length) * 100} size="sm" />
        {items.map((i) => (
          <Group key={i.key} gap="sm" wrap="nowrap" align="flex-start" data-testid={`setup-${i.key}`} data-done={i.done}>
            <ThemeIcon size={22} radius="xl" color={i.done ? 'green' : 'gray'} variant={i.done ? 'filled' : 'light'}>
              {i.done ? <IconCheck size={14} /> : <IconCircleDashed size={14} />}
            </ThemeIcon>
            <div>
              {i.done ? (
                <Text c="dimmed" td="line-through">
                  {t(`setup.${i.key}`)}
                </Text>
              ) : (
                <Anchor component={Link} to={i.link} fw={500}>
                  {t(`setup.${i.key}`)}
                </Anchor>
              )}
              {!i.done && (
                <Text size="xs" c="dimmed">
                  {t(`setup.${i.key}Hint`)}
                </Text>
              )}
            </div>
          </Group>
        ))}
      </Stack>
    </Card>
  );
}
