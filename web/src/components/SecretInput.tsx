import { Group, PasswordInput, Text, type PasswordInputProps } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useState, type KeyboardEvent } from 'react';
import { useTranslation } from 'react-i18next';

const ARABIC_LETTER = /[\u0600-\u06FF\u0750-\u077F]/;

/**
 * A password box that warns when Caps Lock is on or the keyboard is typing Arabic letters: the
 * two usual reasons a right password is refused, and five refusals lock the account.
 */
export function SecretInput({ description, onKeyDown, onKeyUp, ...props }: PasswordInputProps) {
  const { t } = useTranslation();
  const [caps, setCaps] = useState(false);
  const track = (e: KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState?.('CapsLock') ?? false);
  const arabic = typeof props.value === 'string' && ARABIC_LETTER.test(props.value);
  const warning = arabic ? t('auth.arabicKeyboard') : caps ? t('auth.capsLock') : null;
  return (
    <PasswordInput
      {...props}
      onKeyDown={(e) => {
        track(e);
        onKeyDown?.(e);
      }}
      onKeyUp={(e) => {
        track(e);
        onKeyUp?.(e);
      }}
      description={
        warning ? (
          <Group gap={4} wrap="nowrap" c="orange.8" data-testid="keyboard-warning">
            <IconAlertTriangle size={14} />
            <Text span size="xs" c="orange.8">
              {warning}
            </Text>
          </Group>
        ) : (
          description
        )
      }
      inputWrapperOrder={['label', 'input', 'description', 'error']}
    />
  );
}
