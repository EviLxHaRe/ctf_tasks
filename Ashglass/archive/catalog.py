from dataclasses import dataclass
from pathlib import Path


WRITEUPS = Path(__file__).resolve().parent / "writeups"


@dataclass(frozen=True)
class Article:
    slug: str
    title: str
    summary: str

    @property
    def filename(self):
        return f"{self.slug}.md"


ARTICLES = (
    Article('loginator', 'Логинатор',
            'Как собрать сообщение из адресов в журнале HTTP.'),
    Article('reincarnation', 'Реинкарнация',
            'Что можно восстановить из образа с удалёнными файлами.'),
    Article('png-stealer', 'PNG Stealer',
            'Как найти переданный файл, имея только запись сеанса.'),
    Article('http-listen', 'HTTP Listen',
            'Два объекта с одним именем в одном дампе трафика.'),
    Article('ghosts', 'Призраки прошлого',
            'След устаревшего протокола в сетевом захвате.'),
    Article('paper-plane', 'Тайный поклонник',
            'Бумажный самолётик и изображения из сетевого захвата.'),
    Article('traffic-inspector', 'Traffic inspector',
            'Как восстановить порядок символов в коротких HTTP-ответах.'),
    Article('log-inspector', 'Log inspector',
            'Что журнал запросов рассказывает о последовательности сравнений.'),
    Article('secret-agent', 'Секретный агент',
            'Небольшой текстовый файл помогает опознать протокол в TCP-потоке.'),
)
BY_FILENAME = {article.filename: article for article in ARTICLES}
BY_SLUG = {article.slug: article for article in ARTICLES}
