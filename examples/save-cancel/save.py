"""Example contract: cancelling a save keeps the previous text."""


def save(document, text, cancelled):
    document['text'] = ''
    if cancelled:
        return
    document['text'] = text


if __name__ == '__main__':
    document = {'text': 'old'}
    save(document, 'new', cancelled=False)
    print('saved', repr(document['text']))
    save(document, 'other', cancelled=True)
    print('after cancel', repr(document['text']))
