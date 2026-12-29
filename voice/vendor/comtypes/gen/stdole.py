from enum import IntFlag

import comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 as __wrapper_module__
from comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 import (
    DISPMETHOD, FontEvents, OLE_YPOS_CONTAINER, Gray, StdFont,
    VgaColor, OLE_XSIZE_CONTAINER, COMMETHOD, Font, OLE_HANDLE,
    OLE_CANCELBOOL, OLE_YSIZE_CONTAINER, IFontDisp, OLE_YSIZE_PIXELS,
    IPicture, IDispatch, Color, IEnumVARIANT, typelib_path,
    DISPPARAMS, IFontEventsDisp, FONTSTRIKETHROUGH, Unchecked,
    Library, _lcid, Checked, OLE_YPOS_PIXELS, OLE_XSIZE_HIMETRIC,
    HRESULT, FONTUNDERSCORE, OLE_XPOS_PIXELS, Default, FONTITALIC,
    OLE_XSIZE_PIXELS, FONTBOLD, FONTSIZE, IPictureDisp, Picture,
    IFont, OLE_ENABLEDEFAULTBOOL, EXCEPINFO, OLE_YSIZE_HIMETRIC,
    OLE_XPOS_CONTAINER, dispid, OLE_YPOS_HIMETRIC, _check_version,
    BSTR, GUID, CoClass, IUnknown, DISPPROPERTY, OLE_COLOR,
    VARIANT_BOOL, StdPicture, Monochrome, OLE_OPTEXCLUSIVE,
    OLE_XPOS_HIMETRIC, FONTNAME
)


class OLE_TRISTATE(IntFlag):
    Unchecked = 0
    Checked = 1
    Gray = 2


class LoadPictureConstants(IntFlag):
    Default = 0
    Monochrome = 1
    VgaColor = 2
    Color = 4


__all__ = [
    'FontEvents', 'FONTUNDERSCORE', 'OLE_YPOS_CONTAINER',
    'OLE_XPOS_PIXELS', 'Default', 'FONTITALIC', 'Gray', 'StdFont',
    'FONTNAME', 'VgaColor', 'OLE_XSIZE_CONTAINER', 'FONTBOLD',
    'FONTSIZE', 'IPictureDisp', 'Font', 'Picture', 'IFont',
    'OLE_ENABLEDEFAULTBOOL', 'OLE_HANDLE', 'OLE_CANCELBOOL',
    'OLE_YSIZE_HIMETRIC', 'OLE_TRISTATE', 'OLE_XPOS_CONTAINER',
    'OLE_YSIZE_CONTAINER', 'IFontDisp', 'OLE_YSIZE_PIXELS',
    'IPicture', 'OLE_YPOS_HIMETRIC', 'Color', 'typelib_path',
    'IFontEventsDisp', 'FONTSTRIKETHROUGH', 'Unchecked', 'Library',
    'LoadPictureConstants', 'OLE_COLOR', 'StdPicture', 'Monochrome',
    'Checked', 'OLE_YPOS_PIXELS', 'OLE_OPTEXCLUSIVE',
    'OLE_XPOS_HIMETRIC', 'OLE_XSIZE_PIXELS', 'OLE_XSIZE_HIMETRIC'
]

