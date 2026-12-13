# -*- coding: utf-8 -*-

from . import test_dss_notifications
from . import test_dss_stock_location
from . import test_dss_service
from . import test_dss_closure
from . import test_dss_quantities
from . import test_dss_basculement_retour
# Ces deux imports sont nécessaires : sous Odoo 10, la clé "tests" du
# manifeste est informative, mais le chargeur Python parcourt tests/__init__.py.
from . import test_dss_security
from . import test_dss_no_parallel_circuit
from . import test_dss_double_validation
from . import test_dss_stock_alert
from . import test_dss_serial_multi
from . import test_dss_am03_series_valide_magasin
from . import test_dss_serial_scenarios
from . import test_dss_serie_demandeur
