from .files import FileRoutesMixin
from .pages import PageRoutesMixin
from .services import ServiceRoutesMixin
from .transfer import TransferRoutesMixin
from .sync import SyncRoutesMixin
from .cuts import CutRoutesMixin
from .discovery import DiscoveryRoutesMixin

__all__ = ['FileRoutesMixin', 'PageRoutesMixin', 'ServiceRoutesMixin', 'TransferRoutesMixin',
           'SyncRoutesMixin', 'CutRoutesMixin', 'DiscoveryRoutesMixin']
