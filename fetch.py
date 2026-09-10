import json
import random
with open("questions.json", "r") as f:
    text = f.read()
    y = json.loads(text)
    problems = y['result']['problems']
    random.shuffle(problems)

def find_questions_by_rating(lowerbound, upperbound, n_questions=5):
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

print_bag(find_questions_by_rating(1000, 1200))
