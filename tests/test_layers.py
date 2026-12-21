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
