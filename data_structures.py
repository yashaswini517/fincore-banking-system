"""Custom and specialized data structures for banking operations."""

from collections import deque
from typing import Deque, Dict, Iterator, List, Optional
from models import Account, Transaction


class TransactionNode:
    """Node inside a singly linked list of transactions."""

    def __init__(self, transaction: Transaction, next_node: Optional["TransactionNode"] = None) -> None:
        self.transaction = transaction
        self.next: Optional["TransactionNode"] = next_node


class TransactionLinkedList:
    """Singly linked list representing an individual account's transaction history."""

    def __init__(self) -> None:
        self.head: Optional[TransactionNode] = None
        self.tail: Optional[TransactionNode] = None
        self._size: int = 0

    def append(self, transaction: Transaction) -> None:
        """Append a transaction node at the tail of the linked list in O(1) time."""
        node = TransactionNode(transaction)
        if self.head is None:
            self.head = node
            self.tail = node
        else:
            assert self.tail is not None
            self.tail.next = node
            self.tail = node
        self._size += 1

    def remove_by_reference(self, reference_id: str) -> bool:
        """Remove a transaction matching reference_id from the linked list."""
        prev: Optional[TransactionNode] = None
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
        """Return transactions as a standard Python list from head to tail."""
        return list(self)

    def __iter__(self) -> Iterator[Transaction]:
        curr = self.head
        while curr is not None:
            yield curr.transaction
            curr = curr.next

    def __len__(self) -> int:
        return self._size


class PendingTransactionQueue:
    """FIFO queue for pending transaction requests awaiting sequential execution."""

    def __init__(self) -> None:
        self._queue: Deque[Dict] = deque()

    def enqueue(self, request: Dict) -> None:
        """Add a pending transaction request to the back of the queue."""
        self._queue.append(request)

    def dequeue(self) -> Optional[Dict]:
        """Remove and return the oldest pending transaction request from the front."""
        if not self._queue:
            return None
        return self._queue.popleft()

    def peek(self) -> Optional[Dict]:
        """Inspect the next transaction request without removing it."""
        if not self._queue:
            return None
        return self._queue[0]

    def to_list(self) -> List[Dict]:
        """Return a snapshot list of queued requests."""
        return list(self._queue)

    def __len__(self) -> int:
        return len(self._queue)


class RecentTransactionStack:
    """LIFO stack for viewing most recent transactions and undoing the last transaction."""

    def __init__(self) -> None:
        self._stack: List[Transaction] = []

    def push(self, transaction: Transaction) -> None:
        """Push a completed transaction onto the top of the stack."""
        self._stack.append(transaction)

    def pop(self) -> Optional[Transaction]:
        """Pop and return the most recently pushed transaction."""
        if not self._stack:
            return None
        return self._stack.pop()

    def peek(self) -> Optional[Transaction]:
        """View the top transaction without removing it."""
        if not self._stack:
            return None
        return self._stack[-1]

    def recent(self, count: int = 10) -> List[Transaction]:
        """Return up to `count` most recent transactions (newest first)."""
        if count <= 0:
            return []
        return list(reversed(self._stack[-count:]))

    def remove_by_reference(self, reference_id: str) -> None:
        """Remove a specific transaction reference if present in the stack."""
        self._stack = [tx for tx in self._stack if tx.reference_id != reference_id]

    def __len__(self) -> int:
        return len(self._stack)


class AccountLookupMap:
    """Hash map (dictionary) for O(1) account lookup by account number."""

    def __init__(self) -> None:
        self._by_number: Dict[str, Account] = {}

    def add_or_update(self, account: Account) -> None:
        """Insert or update an Account indexed by its account number."""
        self._by_number[account.account_number] = account

    def get(self, account_number: str) -> Optional[Account]:
        """Retrieve an Account by account number in O(1) average time."""
        return self._by_number.get(account_number)

    def remove(self, account_number: str) -> bool:
        """Delete an account from the hash map."""
        return self._by_number.pop(account_number, None) is not None

    def exists(self, account_number: str) -> bool:
        """Check whether an account number exists in the hash map."""
        return account_number in self._by_number

    def all_accounts(self) -> List[Account]:
        """Return all accounts as a list."""
        return list(self._by_number.values())

    def by_customer(self, customer_id: str) -> List[Account]:
        """Return all accounts belonging to a given customer_id."""
        return [acc for acc in self._by_number.values() if acc.customer_id == customer_id]

    def __len__(self) -> int:
        return len(self._by_number)
