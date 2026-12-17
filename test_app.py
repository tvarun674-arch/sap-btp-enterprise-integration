import unittest
import app

class Rules(unittest.TestCase):
    def setUp(self):
        self.db=app.connect(':memory:')
        self.addCleanup(self.db.close)
        app.save(self.db,app.sample)

    def test_exception(self):
        row=app.report(self.db).fetchone()
        self.assertEqual(row['status'],'Retry')
        self.assertEqual(row['delay_seconds'],60)

    def test_correction(self):
        values=app.sample.copy()
        values[3]=200
        app.save(self.db,values,1)
        self.assertEqual(app.report(self.db).fetchone()['status'],'Delivered')
        self.assertEqual(len(list(self.db.execute('select * from changes'))),2)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            app.save(self.db,[-1]+app.sample[1:])
        self.assertEqual(len(list(app.report(self.db))),1)

    def test_batch(self):
        app.seed(self.db,1000)
        self.assertEqual(len(list(app.report(self.db))),1001)
