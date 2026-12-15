<?php

namespace App\UXor\DataTableLive;

use Symfony\UX\LiveComponent\Attribute\LiveAction;
use Symfony\UX\LiveComponent\Attribute\LiveProp;

/**
 * Bounded row selection state and Live actions for {@see AbstractLiveDataTable}.
 *
 * @require-extends AbstractLiveDataTable
 */
trait LiveTableSelectionTrait
{
    /**
     * The ids of the selected rows, on every page; hydrateSelectedIds() bounds what the browser sends.
     *
     * @var list<string>
     */
    #[LiveProp(writable: true, hydrateWith: 'hydrateSelectedIds')]
    public array $selectedIds = [];

    /** @var array<string, true>|null the selected ids as keys, for isSelected() */
    private ?array $selectedLookup = null;

    /**
     * Whether rows can be selected. Override it to return false for a table without bulk actions.
     */
    public function selectable(): bool
    {
        return true;
    }

    /**
     * The most rows the selection holds: past it, "Select this page" and the unchecked boxes stop adding rows.
     */
    public function maxSelection(): int
    {
        return 1_000;
    }

    /**
     * Whether the selection holds maxSelection() rows.
     */
    public function isSelectionFull(): bool
    {
        return \count($this->selectedIds) >= $this->maxSelection();
    }

    /**
     * Reads the selection the browser sends before anything else uses it: its first maxSelection() entries only, and
     * of those, the scalar ids of at most SELECTED_ID_MAX_LENGTH characters, once each.
     *
     * @return list<string>
     */
    public function hydrateSelectedIds(mixed $data): array
    {
        if (!\is_array($data)) {
            return [];
        }

        $ids = [];
        foreach (\array_slice($data, 0, $this->maxSelection()) as $id) {
            // characters, not bytes; the byte count first, so a huge string is not scanned (4 bytes at most each)
            if (\is_scalar($id) && \strlen((string) $id) <= 4 * AbstractLiveDataTable::SELECTED_ID_MAX_LENGTH
                && mb_strlen((string) $id, 'UTF-8') <= AbstractLiveDataTable::SELECTED_ID_MAX_LENGTH) {
                $ids[(string) $id] = true;
            }
        }

        // numeric ids became integer keys
        return array_map('strval', array_keys($ids));
    }

    /**
     * Adds the rows of the current page to the selection; the rows selected on other pages stay selected.
     */
    #[LiveAction]
    public function selectPage(): void
    {
        $ids = array_fill_keys($this->selectedIds, true);
        foreach ($this->getView()->result->rows as $row) {
            if (\count($ids) >= $this->maxSelection()) {
                break;
            }
            $ids[(string) $this->rowId($row)] = true;
        }
        $this->selectedIds = array_map('strval', array_keys($ids));
    }

    #[LiveAction]
    public function clearSelection(): void
    {
        $this->selectedIds = [];
    }

    /**
     * Whether a row is selected.
     */
    public function isSelected(mixed $row): bool
    {
        $this->selectedLookup ??= array_fill_keys($this->selectedIds, true);

        return isset($this->selectedLookup[(string) $this->rowId($row)]);
    }

    protected function resetSelectionLookup(): void
    {
        $this->selectedLookup = null;
    }
}
