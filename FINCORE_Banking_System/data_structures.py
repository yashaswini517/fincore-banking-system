"""Custom data structures used for transaction processing, history, undo, and lookup.

Data structures included:
1. TransactionLinkedList: Singly linked list for per-account chronological history.
2. TransactionQueue / PendingTransactionQueue: FIFO queue (deque) for ordered pending execution.
3. TransactionStack / RecentTransactionStack: LIFO stack for recent inspection and undo.
4. AccountDirectory / AccountLookupMap: Hash map (dict) for O(1) account lookup by account number.
"""

from collections import deque
from typing import Any, Deque, Dict, Iterator, List, Optional

from models import Account, Transaction


class _HistoryNode:
    """Internal node for the singly linked list holding one Transaction."""

    def __init__(self, transaction: Transaction) -> None:
        self.transaction: Transaction = transaction
        self.next: Optional["_HistoryNode"] = None


class TransactionLinkedList:
    """Singly linked list storing transaction history for a single bank account."""

    def __init__(self) -> None:
        self.head: Optional[_HistoryNode] = None
        self.tail: Optional[_HistoryNode] = None
        self._size: int = 0

    def append(self, transaction: Transaction) -> None:
        """Append a transaction to the end of the account's history in O(1) time."""
        node = _HistoryNode(transaction)
        if self.tail is None:
            self.head = node
            self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self._size += 1

    def remove_by_reference(self, reference_id: str) -> bool:
        """Remove a transaction matching `reference_id` from the linked list."""
        prev: Optional[_HistoryNode] = None
        curr = self.head
        while curr is not None:
            if curr.transaction.reference_id == reference_id:
                if prev is None:
                    self.head = curr.next
                else:
                    prev.next = curr.next
                if curr is self.tail:
                    self.tail = prev
                self._size -= 1
                return True
            prev = curr
            curr = curr.next
        return False

    def to_list(self) -> List[Transaction]:
        """Return all transactions in chronological order as a Python list."""
        return list(self)

    def get_recent(self, limit: int = 10) -> List[Transaction]:
        """Return up to the last `limit` transactions (newest first)."""
        return list(reversed(self.to_list()[-limit:]))

    def __len__(self) -> int:
        return self._size

    def __iter__(self) -> Iterator[Transaction]:
        current = self.head
        while current is not None:
            yield current.transaction
            current = current.next


class TransactionQueue:
    """FIFO (First-In, First-Out) queue for pending banking transactions."""

    def __init__(self) -> None:
        self._queue: Deque[Dict[str, Any]] = deque()

    def enqueue(self, request_payload: Dict[str, Any]) -> None:
        """Add a pending transaction request to the back of the queue."""
        self._queue.append(request_payload)

    def dequeue(self) -> Optional[Dict[str, Any]]:
        """Remove and return the oldest pending transaction request, or None if empty."""
        if not self._queue:
            return None
        return self._queue.popleft()

    def peek(self) -> Optional[Dict[str, Any]]:
        """Inspect the next transaction to be processed without removing it."""
        return self._queue[0] if self._queue else None

    def is_empty(self) -> bool:
        """Return True when no pending transactions remain."""
        return len(self._queue) == 0

    def list_pending(self) -> List[Dict[str, Any]]:
        """Return a snapshot list of all currently queued transactions."""
        return list(self._queue)

    def to_list(self) -> List[Dict[str, Any]]:
        """Alias for list_pending()."""
        return list(self._queue)

    def __len__(self) -> int:
        return len(self._queue)


class TransactionStack:
    """LIFO (Last-In, First-Out) stack for recent transaction inspection and undo."""

    def __init__(self, max_size: int = 200) -> None:
        self._stack: List[Transaction] = []
        self._max_size = max_size

    def push(self, transaction: Transaction) -> None:
        """Push a completed transaction onto the top of the stack."""
        self._stack.append(transaction)
        if len(self._stack) > self._max_size:
            self._stack.pop(0)

    def pop(self) -> Optional[Transaction]:
        """Remove and return the most recent transaction, or None if stack is empty."""
        if not self._stack:
            return None
        return self._stack.pop()

    def peek(self) -> Optional[Transaction]:
        """View the most recent transaction without removing it."""
        return self._stack[-1] if self._stack else None

    def view_recent(self, count: int = 5) -> List[Transaction]:
        """Return the top `count` transactions from newest to oldest without popping."""
        if count <= 0:
            return []
        return list(reversed(self._stack[-count:]))

    def recent(self, count: int = 10) -> List[Transaction]:
        """Alias for view_recent()."""
        return self.view_recent(count)

    def is_empty(self) -> bool:
        """Return True if the stack has no transactions."""
        return len(self._stack) == 0

    def __len__(self) -> int:
        return len(self._stack)


class AccountDirectory:
    """Hash map (Python dictionary) wrapper for fast O(1) lookup by account number."""

    def __init__(self) -> None:
        self._accounts: Dict[str, Account] = {}

    def add(self, account: Account) -> None:
        """Insert or update an account indexed by its account_number."""
        self._accounts[account.account_number] = account

    def add_or_update(self, account: Account) -> None:
        """Alias for add()."""
        self.add(account)

    def get(self, account_number: str) -> Optional[Account]:
        """Retrieve an account in O(1) average time, or None if not found."""
        return self._accounts.get(account_number)

    def remove(self, account_number: str) -> Optional[Account]:
        """Remove an account from the hash map if present."""
        return self._accounts.pop(account_number, None)

    def exists(self, account_number: str) -> bool:
        """Check if an account number exists in O(1) average time."""
        return account_number in self._accounts

    def all_accounts(self) -> List[Account]:
        """Return a list of all accounts in the directory."""
        return list(self._accounts.values())

    def by_customer(self, customer_id: str) -> List[Account]:
        """Return all accounts belonging to a specific customer."""
        return [acc for acc in self._accounts.values() if acc.customer_id == customer_id]

    def as_dict(self) -> Dict[str, Account]:
        """Expose the underlying dictionary mapping."""
        return self._accounts

    def __len__(self) -> int:
        return len(self._accounts)


# Compatibility aliases
PendingTransactionQueue = TransactionQueue
RecentTransactionStack = TransactionStack
AccountLookupMap = AccountDirectory
