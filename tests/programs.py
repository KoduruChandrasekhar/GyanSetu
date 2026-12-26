"""Typical first- and second-year lab programs used to exercise the engine."""

PROGRAMS = {
    "binary_search": ('''def binary_search(arr, target):
    low = 0
    high = len(arr) - 1
    while low <= high:
        mid = (low + high) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
''', "binary_search([1, 3, 5, 7, 9, 11], 7) == 3\nbinary_search([2, 4, 6, 8], 5) == -1"),
    "second_largest": ('''def second_largest(nums):
    first = second = None
    for n in nums:
        if first is None or n > first:
            second = first
            first = n
        elif n != first and (second is None or n > second):
            second = n
    return second
''', "second_largest([3, 9, 4, 7]) == 7\nsecond_largest([5, 5, 2]) == 2"),
    "bubble_sort_in_place": ('''def bubble_sort(arr):
    n = len(arr)
    for i in range(n):
        for j in range(0, n - i - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
''', "bubble_sort([4, 2, 7, 1])"),
    "factorial": ('''def fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)
''', "fact(5) == 120\nfact(1) == 1"),
    "fibonacci": ('''def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)
''', "fib(6) == 8"),
    "palindrome": ('''def is_palindrome(s):
    left, right = 0, len(s) - 1
    while left < right:
        if s[left] != s[right]:
            return False
        left += 1
        right -= 1
    return True
''', "is_palindrome('level') == True\nis_palindrome('hello') == False"),
    "vowels": ('''def count_vowels(text):
    total = 0
    for ch in text:
        if ch in "aeiou":
            total += 1
    return total
''', "count_vowels('banana') == 3"),
    "brackets": ('''def balanced(s):
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return len(stack) == 0
''', "balanced('([])') == True\nbalanced('([)]') == False\nbalanced('((') == False"),
    "word_count": ('''def word_count(words):
    counts = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    return counts
''', "word_count(['a', 'b', 'a']) == {'a': 2, 'b': 1}"),
    "pattern_print": ('''def triangle(n):
    for i in range(1, n + 1):
        print("*" * i)
''', "triangle(3)"),
    "gcd": ('''def gcd(a, b):
    while b:
        a, b = b, a % b
    return a
''', "gcd(48, 18) == 6\ngcd(17, 5) == 1"),
    "prime": ('''def is_prime(n):
    if n < 2:
        return False
    i = 2
    while i * i <= n:
        if n % i == 0:
            return False
        i += 1
    return True
''', "is_prime(29) == True\nis_prime(21) == False"),
    "class_based": ('''class Stack:
    def __init__(self):
        self.items = []

    def push(self, x):
        self.items.append(x)

    def pop(self):
        return self.items.pop()


def reverse(values):
    st = Stack()
    for v in values:
        st.push(v)
    out = []
    while st.items:
        out.append(st.pop())
    return out
''', "reverse([1, 2, 3]) == [3, 2, 1]"),
    "two_sum_unicode": ('''def two_sum(nums, target):
    # संख्या खोजें
    seen = {}
    for i, n in enumerate(nums):
        need = target - n  # కావాల్సినది
        if need in seen:
            return [seen[need], i]
        seen[n] = i
    return []
''', "two_sum([2, 7, 11, 15], 9) == [0, 1]\ntwo_sum([3, 1, 4, 6], 10) == [2, 3]"),
}
