import time

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from webdriver_manager.chrome import ChromeDriverManager

options = Options()
prefs = {"profile.managed_default_content_settings.geolocation": 2}
options.add_experimental_option("prefs", prefs)

driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()), options=options
)


def main():
    driver.get("https://stocktondiocese.org/parishfinder")

    # loop through

    # click on all categories first
    category_list = driver.find_elements(By.CLASS_NAME, "categoryName")
    for category in category_list:
        category.click()

    # wait for elements to be visible
    time.sleep(2)

    # get all the names
    names = driver.find_elements(By.CLASS_NAME, "name")
    count = 0
    for i in names:
        if i.is_displayed():
            print(i.text)
            count += 1

    print("found:", count)

    driver.quit()


if __name__ == "__main__":
    main()
