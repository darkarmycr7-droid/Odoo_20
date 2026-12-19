import functools

from ..services.registry import REPORTS


def requires(*model_names):
    """ Skip the test unless every model is installed: the module never assumes an Odoo app is. """
    def decorator(test):
        @functools.wraps(test)
        def wrapper(self, *args, **kwargs):
            missing = [name for name in model_names if name not in self.env]
            if missing:
                self.skipTest("not installed: " + ", ".join(missing))
            return test(self, *args, **kwargs)
        return wrapper
    return decorator


def available_keys(env, *prefixes):
    """ Report keys with these prefixes whose Odoo applications are installed. """
    return [key for key in REPORTS if key.startswith(prefixes) and not REPORTS[key].missing_models(env)]
