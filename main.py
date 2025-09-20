from CFScraper import CFScraper
from TwitterToTelegramConverter import TwitterToTelegramConverter


def main():
    scraper = CFScraper()
    converter = TwitterToTelegramConverter(max_video_size_mb=50)
    json_data = scraper.fetch_user("bbwwoai")
    result = converter.convert(json_data)
    print(result)

if __name__ == '__main__':
    main()

