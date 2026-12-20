"""The data structures used by the dashboard and the local helper."""

from dataclasses import dataclass, field


GROUPS = (
    ("Code", ("editor", "editor-file", "terminal")),
    ("Browser", ("tab",)),
    ("Documents", ("pdf", "document")),
    ("Apps", ("application", "explorer")),
)


@dataclass
class TreeNode:
    name: str
    resource: dict | None = None
    children: list = field(default_factory=list)

    def to_dict(self):
        if self.resource is not None:
            return self.resource
        return {"name": self.name, "children": [child.to_dict() for child in self.children]}


def workspace_tree(name, resources):
    root = TreeNode(name)
    for group, kinds in GROUPS:
        children = [TreeNode(item["name"], item) for item in resources if item["kind"] in kinds]
        root.children.append(TreeNode(group, children=children))
    return root


@dataclass
class AVLNode:
    key: str
    value: dict
    left: "AVLNode | None" = None
    right: "AVLNode | None" = None
    height: int = 1


def height(node):
    return node.height if node else 0


def update(node):
    node.height = 1 + max(height(node.left), height(node.right))


def rotate_left(node):
    right = node.right
    node.right, right.left = right.left, node
    update(node)
    update(right)
    return right


def rotate_right(node):
    left = node.left
    node.left, left.right = left.right, node
    update(node)
    update(left)
    return left


class SnapshotIndex:
    def __init__(self):
        self.root = None

    def insert(self, key, value):
        self.root = self._insert(self.root, key, value)

    def _insert(self, node, key, value):
        if node is None:
            return AVLNode(key, value)
        if key < node.key:
            node.left = self._insert(node.left, key, value)
        elif key > node.key:
            node.right = self._insert(node.right, key, value)
        else:
            node.value = value
            return node
        update(node)
        balance = height(node.left) - height(node.right)
        if balance > 1:
            if height(node.left.left) < height(node.left.right):
                node.left = rotate_left(node.left)
            return rotate_right(node)
        if balance < -1:
            if height(node.right.right) < height(node.right.left):
                node.right = rotate_right(node.right)
            return rotate_left(node)
        return node

    def find(self, key, path=None):
        node = self.root
        visited = 0
        while node:
            visited += 1
            if path is not None:
                path.append(node.key)
            if key == node.key:
                return node.value, visited
            node = node.left if key < node.key else node.right
        return None, visited

    def newest_first(self):
        def traverse(node):
            if node:
                yield from traverse(node.right)
                yield node.value
                yield from traverse(node.left)

        return traverse(self.root)


class MaxHeap:
    def __init__(self, resources):
        self.items = [(item["priority"], -position, item) for position, item in enumerate(resources)]
        for index in range(len(self.items) // 2 - 1, -1, -1):
            self._sift_down(index)

    def __bool__(self):
        return bool(self.items)

    def _sift_down(self, index):
        while 2 * index + 1 < len(self.items):
            child = 2 * index + 1
            if child + 1 < len(self.items) and self.items[child + 1][:2] > self.items[child][:2]:
                child += 1
            if self.items[index][:2] >= self.items[child][:2]:
                return
            self.items[index], self.items[child] = self.items[child], self.items[index]
            index = child

    def pop(self):
        item = self.items[0][2]
        last = self.items.pop()
        if self.items:
            self.items[0] = last
            self._sift_down(0)
        return item

    def remaining(self):
        return len(self.items)

    def visible_positions(self):
        """Return saved positions for the top three levels of the current heap."""
        return [-entry[1] for entry in self.items[:7]]
