import { createContext } from 'react';

export interface DiagramActions {
  onToggle(nodeId: string, expanded: boolean): void;
  direction: 'RIGHT' | 'DOWN';
}

export const DiagramActionsContext = createContext<DiagramActions>({ onToggle: () => {}, direction: 'RIGHT' });
