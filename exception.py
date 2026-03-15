"""异常定义模块"""


class MemeGeneratorException(Exception):
    """表情包生成器异常基类"""
    pass


class NetworkError(MemeGeneratorException):
    """网络错误"""
    pass


class NoSuchMeme(MemeGeneratorException):
    """表情包不存在"""
    pass


class TextOverLength(MemeGeneratorException):
    """文字长度超限"""
    pass


class OpenImageFailed(MemeGeneratorException):
    """图片打开失败"""
    pass


class ArgMismatch(MemeGeneratorException):
    """参数不匹配"""
    pass


class ArgParserMismatch(ArgMismatch):
    """参数解析器不匹配"""
    pass


class ArgModelMismatch(ArgMismatch):
    """参数模型不匹配"""
    pass


class ParamsMismatch(MemeGeneratorException):
    """参数不匹配"""
    pass


class ImageNumberMismatch(ParamsMismatch):
    """图片数量不匹配"""
    pass


class TextNumberMismatch(ParamsMismatch):
    """文字数量不匹配"""
    pass


class TextOrNameNotEnough(ParamsMismatch):
    """文字或名称不足"""
    pass


class MemeFeedback(MemeGeneratorException):
    """表情包反馈异常"""
    pass