import json
import random
from pathlib import Path


def load_problemset():
    path = Path(__file__).with_name("questions.json")
    return json.loads(path.read_text(encoding="utf-8"))["result"]

def find_questions_by_rating(lowerbound, upperbound, n_questions=5):
    problems = load_problemset()["problems"]
    random.shuffle(problems)
    bag = []
    for question in problems:
        if 'rating' not in question.keys():
            continue
        if int(question['rating']) >= lowerbound and int(question['rating']) <= upperbound:
            bag.append(question)
            if len(bag) == n_questions:
                return bag
    return bag

def print_bag(bag):
    for problem in bag:
        #url = 'https://codeforces.com/problemset/problem/' + problem['contestId'] + '/' + problem['index']
        print(str(problem['contestId']) + problem['index'] + ' - ' + problem['name'] + ' rating: ' + str(problem['rating']))

if __name__ == "__main__":
    print_bag(find_questions_by_rating(1000, 1200))
