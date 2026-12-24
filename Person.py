from datetime import datetime, date

class Person:
    def __init__(self, name, email, exclude=None, active=True):
        self.name = name
        self.email = email
        self.exclude = exclude if exclude is not None else []
        self.active = active
        self.partner = None

    def get_attributes(self) -> dict:
        return vars(self)

class Kid(Person):
    def __init__(self, name, email, birthdate, exclude=None, active=True):
        Person.__init__(self, name, email, exclude=exclude, active=active)
        try:
            self.birthdate = datetime.strptime(birthdate, "%d-%m-%Y").date()
        except ValueError:
            raise ValueError(f"Invalid date format for {name}. Expected DD-MM-YYYY, got: {birthdate}")
        if self.birthdate > date.today():
            raise ValueError(f"Birthdate for {name} is in the future: {birthdate}")
        self.age = self._calculate_age()
    
    def _calculate_age(self) -> str:
        today = date.today()
        age_years = today.year - self.birthdate.year - ((today.month, today.day) < (self.birthdate.month, self.birthdate.day))
        age_months = (today.year - self.birthdate.year) * 12 + (today.month - self.birthdate.month)
        
        if age_years >= 1:
            return f"{age_years} {'any' if age_years == 1 else 'anys'}"
        else:
            if today.day < self.birthdate.day:
                age_months -= 1
            return f"{age_months} {'mes' if age_months == 1 else 'mesos'}"
