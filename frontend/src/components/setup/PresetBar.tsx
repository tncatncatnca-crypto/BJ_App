import React, { useState } from 'react';
import { Button, Input, Select } from '../ui/primitives';
import type { RulePreset } from '../../types/blackjack';

interface PresetBarProps {
  presets: RulePreset[];
  selectedId: string | null;
  busy: boolean;
  message: string | null;
  canSave: boolean;
  onSelect: (id: string | null) => void;
  onSave: () => void;
  onSaveAs: (name: string) => void;
  onDelete: () => void;
}

export const PresetBar: React.FC<PresetBarProps> = ({
  presets,
  selectedId,
  busy,
  message,
  canSave,
  onSelect,
  onSave,
  onSaveAs,
  onDelete,
}) => {
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const nameValid = name.trim().length > 0 && name.trim().length <= 120;

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="preset-bar">
      <span className="text-xs font-semibold uppercase tracking-wider text-stealth-muted">Preset</span>
      <Select
        data-testid="preset-select"
        className="w-56"
        value={selectedId ?? ''}
        onChange={(e) => onSelect(e.target.value || null)}
      >
        <option value="">— Unsaved setup —</option>
        {presets.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </Select>
      <Button size="sm" data-testid="preset-save" disabled={busy || !canSave || !selectedId} onClick={onSave}>
        Save
      </Button>
      <Button
        size="sm"
        data-testid="preset-save-as"
        disabled={busy || !canSave}
        onClick={() => setNaming((v) => !v)}
      >
        Save As…
      </Button>
      <Button
        size="sm"
        variant="outline"
        data-testid="preset-delete"
        disabled={busy || !selectedId}
        onClick={onDelete}
      >
        Delete
      </Button>
      {naming && (
        <span className="flex items-center gap-1.5">
          <Input
            data-testid="preset-name-input"
            className="w-44"
            placeholder="Preset name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Button
            size="sm"
            variant="primary"
            data-testid="preset-name-confirm"
            disabled={!nameValid || busy}
            onClick={() => {
              onSaveAs(name.trim());
              setName('');
              setNaming(false);
            }}
          >
            Create
          </Button>
        </span>
      )}
      {message && (
        <span className="text-[11px] font-mono text-stealth-muted" data-testid="preset-message">
          {message}
        </span>
      )}
    </div>
  );
};
