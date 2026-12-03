"""Fictional demo utility: format one note title. No external dependencies."""
def format_title(text):
    return ' '.join(text.strip().split())

if __name__ == '__main__':
    print(format_title('  Hello   capsule  '))
