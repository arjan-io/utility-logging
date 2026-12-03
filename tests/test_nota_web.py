import unittest
from http import HTTPStatus
from unittest.mock import Mock, patch

from nuts import nota_web


class NotaWebTests(unittest.TestCase):
    def test_public_routes_show_read_only_page_without_admin_navigation(self):
        for path in ("/", "/nota", "/nota.php"):
            connection = Mock()
            with patch.object(nota_web.nota, "page", return_value="<h1>Nota</h1>") as page:
                status, body = nota_web.render(path, connect=lambda: connection)
            self.assertEqual(status, HTTPStatus.OK)
            self.assertEqual(body, "<h1>Nota</h1>")
            page.assert_called_once_with(connection, navigation="")
            connection.close.assert_called_once()

    def test_admin_routes_never_open_database(self):
        connect = Mock(side_effect=AssertionError("database accessed"))
        for path in ("/advances", "/stroom", "/gas", "/water", "/setup",
                     "/new", "/withdraw"):
            status, _ = nota_web.render(path, connect=connect)
            self.assertEqual(status, HTTPStatus.NOT_FOUND)
        connect.assert_not_called()

    def test_public_html_does_not_link_to_admin(self):
        connection = Mock()
        with patch.object(nota_web.nota, "report", return_value=None):
            status, body = nota_web.render("/", connect=lambda: connection)
        self.assertEqual(status, HTTPStatus.OK)
        self.assertIn("Verwachte nota", body)
        self.assertNotIn("/advances", body)
        self.assertNotIn("/setup", body)
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
