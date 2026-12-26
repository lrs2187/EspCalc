class Host:
    """The small service dictionary an Application exposes to its views."""

    __slots__ = ("_services",)

    def __init__(self):
        self._services = {}

    def register(self, service_key, service):
        if service_key in self._services:
            raise ValueError("service already registered: %r" % (service_key,))
        self._services[service_key] = service
        return service

    def get_service(self, service_key):
        if service_key not in self._services:
            raise KeyError(service_key)
        return self._services[service_key]

    def has_service(self, service_key):
        return service_key in self._services
