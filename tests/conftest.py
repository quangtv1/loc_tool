import os
import sys
import tempfile

os.environ['HOSOPDF_DATA'] = tempfile.mkdtemp(prefix='hosopdf_t')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
