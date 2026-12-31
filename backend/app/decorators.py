from colorama import Fore, Style, init

init(autoreset=True)
def printred(text):
    print(Fore.RED + text + Style.RESET_ALL)

def printyellow(text):
    print(Fore.YELLOW + text + Style.RESET_ALL)

def printgreen(text):
    print(Fore.GREEN + text + Style.RESET_ALL)
