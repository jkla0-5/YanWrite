"""Run the offline workbench with verified handling of a prescribed signature."""
from argparse import ArgumentParser
from contextlib import contextmanager
import sys

from serve_review import HERE, Workbench as PriorWorkbench, restrict_network, study_server

sys.path.insert(0,str(HERE/"alias_review"))
from product_alias import correct_initial


class Workbench(PriorWorkbench):
    def initial_review(self, task, text):
        initial = super().initial_review(task,text)
        return correct_initial(initial,task,text)


@contextmanager
def signed_server(port):
    with study_server(port) as server:
        server.runtime = Workbench(server.device)
        server.product = server.product.replace(b"1.42.0-arrangements",b"1.42.1-arrangements").replace(
            "1.42.0 本机".encode(),"1.42.1 本机".encode())
        yield server


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--port",type=int,default=8223)
    options = cli.parse_args()
    sys.addaudithook(restrict_network)
    with signed_server(options.port) as http:
        print(f"研写工作台（本机研究版） http://127.0.0.1:{http.server_port}/",flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
