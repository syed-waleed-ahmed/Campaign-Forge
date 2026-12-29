"""Workflow definitions a caller can run: the built-in templates plus their own.

Custom definitions are validated against the agent registry before they are
stored, belong to one scope, cannot reuse a built-in id, and are capped per
scope. They are validated again when they are read: another version of the
program or a missing plugin can make one invalid. Such a one is named by
:meth:`WorkflowCatalog.invalid` and does not hide the others (ADR-053).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..core.registry import AgentRegistry
from ..domain.scope import Scope
from ..exceptions import (
    CapacityError,
    ConfigurationError,
    NotFoundError,
    WorkflowValidationError,
)
from ..logging_config import get_logger
from ..orchestration.definition import WorkflowDefinition, load_definition, validate_definition
from ..orchestration.templates import BUILTIN_TEMPLATES, DEFAULT_TEMPLATE, get_template
from ..storage import WorkflowStore

MAX_CUSTOM_WORKFLOWS = 50
#: The workflow a campaign request runs when it names none.
DEFAULT_CAMPAIGN = DEFAULT_TEMPLATE

WorkflowSource = Literal["builtin", "custom"]

_log = get_logger("workflows")


@dataclass(frozen=True)
class CatalogEntry:
    definition: WorkflowDefinition
    source: WorkflowSource


class WorkflowCatalog:
    def __init__(
        self, registry: AgentRegistry, store: WorkflowStore, *, limit: int = MAX_CUSTOM_WORKFLOWS
    ) -> None:
        self._registry = registry
        self._store = store
        self._limit = limit

    def save(self, scope: Scope, definition: WorkflowDefinition) -> CatalogEntry:
        """Validate and store (or replace) a custom definition for ``scope``.

        Raises:
            ConfigurationError: if it reuses a built-in id.
            WorkflowValidationError: if it is invalid for the registry.
            CapacityError: if the scope already stores the maximum.
        """
        if definition.id in BUILTIN_TEMPLATES:
            raise ConfigurationError(
                f"{definition.id!r} is a built-in workflow id; choose another id."
            )
        validate_definition(definition, self._registry)
        data = definition.model_dump(mode="json")
        if not self._store.save(scope, definition.id, data, limit=self._limit):
            raise CapacityError(
                f"This key already stores {self._limit} workflows, which is the limit. "
                "Delete one first."
            )
        return self.get(scope, definition.id)

    def get(self, scope: Scope, workflow_id: str) -> CatalogEntry:
        """A built-in template or one of ``scope``'s own definitions.

        Raises:
            NotFoundError: if neither exists.
            WorkflowValidationError: if the stored definition is not valid any more.
        """
        if workflow_id in BUILTIN_TEMPLATES:
            return CatalogEntry(get_template(workflow_id), "builtin")
        text = self._store.get(scope, workflow_id)
        if text is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found.")
        return self._read(workflow_id, text)

    def entries(self, scope: Scope) -> list[CatalogEntry]:
        """The built-in templates, then what ``scope`` saved and can still run."""
        builtin = [CatalogEntry(info.build(), "builtin") for info in BUILTIN_TEMPLATES.values()]
        return builtin + self._own(scope)[0]

    def invalid(self, scope: Scope) -> list[str]:
        """The ids of ``scope``'s definitions that are not valid any more."""
        return self._own(scope)[1]

    def delete(self, scope: Scope, workflow_id: str) -> None:
        """Delete one of ``scope``'s own definitions, also one that is not valid any more.

        Raises:
            NotFoundError: if there is none with this id.
        """
        if not self._store.delete(scope, workflow_id):
            raise NotFoundError(f"You have no workflow {workflow_id!r} of your own.")

    def _own(self, scope: Scope) -> tuple[list[CatalogEntry], list[str]]:
        entries, invalid = [], []
        for workflow_id, text in self._store.all(scope).items():
            try:
                entries.append(self._read(workflow_id, text))
            except WorkflowValidationError as exc:
                _log.warning("workflow %s was left out: %s", workflow_id, exc)
                invalid.append(workflow_id)
        return entries, invalid

    def _read(self, workflow_id: str, text: str) -> CatalogEntry:
        try:
            if workflow_id in BUILTIN_TEMPLATES:
                raise WorkflowValidationError(["a built-in workflow has this id now"])
            definition = load_definition(text)
            validate_definition(definition, self._registry)
        except WorkflowValidationError as exc:
            raise WorkflowValidationError(
                [f"stored workflow {workflow_id!r}: {problem}" for problem in exc.problems]
            ) from None
        return CatalogEntry(definition, "custom")
