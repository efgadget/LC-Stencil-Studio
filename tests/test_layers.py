"""Pure layer metadata, migration and ordering tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from core.layers import Layer,default_layer,normalize_layer,duplicate_name,move_layer,MAX_LAYER_NAME


class LayerTests(unittest.TestCase):
    def test_default_and_editability(self):
        self.assertEqual(default_layer("logo.png"),Layer("logo.png"))
        self.assertEqual(default_layer(""),Layer("Immagine"))
        self.assertTrue(default_layer("logo").editable)
        self.assertFalse(Layer("x",visible=False).editable)
        self.assertFalse(Layer("x",locked=True).editable)
        self.assertEqual(normalize_layer({"name":"  Logo  ","visible":False,"locked":True}),Layer("Logo",False,True))

    def test_reject_invalid_layer_metadata(self):
        for value in (None, {}, {"name":"x","visible":1,"locked":False},
                      {"name":"x","visible":True,"locked":"false"},
                      {"name":"","visible":True,"locked":False},
                      {"name":"x\ny","visible":True,"locked":False},
                      {"name":"x"*(MAX_LAYER_NAME+1),"visible":True,"locked":False}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                normalize_layer(value)
        self.assertEqual(len(duplicate_name("A"*MAX_LAYER_NAME)),MAX_LAYER_NAME)
        self.assertTrue(duplicate_name("Logo").endswith("(copia)"))

    def test_order_bottom_to_top_and_identity(self):
        a,b,c=object(),object(),object()
        items=[a,b,c]
        self.assertEqual(move_layer(items,0,2),[b,c,a])
        self.assertEqual(move_layer(items,2,0),[c,a,b])
        self.assertEqual(items,[a,b,c])
        with self.assertRaises(ValueError):
            move_layer(items,0,3)

    def test_operation_and_group_metadata_legacy_defaults(self):
        old={"name":"Logo","visible":True,"locked":False}
        self.assertEqual(normalize_layer(old).state(),old)
        self.assertEqual(normalize_layer(old).operation,"cut")
        self.assertEqual(normalize_layer(old).group,"")
        data=dict(old,group=" Scritte ",operation="engrave")
        self.assertEqual(normalize_layer(data),Layer("Logo",group="Scritte",operation="engrave"))
        for changes in ({"operation":"laser"}, {"operation":True}, {"group":None},
                        {"group":"a\nb"}, {"group":"x"*129}, {"unknown":1}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                normalize_layer(dict(old,**changes))

    def test_configure_group_membership_rename_and_collision(self):
        from core.layers import configure_groups
        layers={"a":Layer("A",group="G"),"b":Layer("B",group="G",locked=True),
                "c":Layer("C",group="Other",operation="reference"),"d":Layer("D")}
        plan=configure_groups(layers,"G","New",{"a","c"})
        self.assertEqual(plan["a"].group,"New")
        self.assertEqual(plan["b"].group,"")
        self.assertTrue(plan["b"].locked)
        self.assertEqual(plan["c"].group,"New")
        self.assertEqual(plan["c"].operation,"reference")
        self.assertEqual(layers["a"].group,"G")
        self.assertNotIn("d",plan)
        plan=configure_groups(layers,"","G",{"d"})
        self.assertEqual(set(plan),{"d"})
        self.assertEqual(plan["d"].group,"G")
        for old,name,ids in (("G","Other",{"a"}),("G","",{"a"}),("G","N",set()),
                             ("G","N",{"not-present"})):
            with self.assertRaises(ValueError):
                configure_groups(layers,old,name,ids)
