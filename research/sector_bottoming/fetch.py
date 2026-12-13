import yfinance as yf
T=["1617.T","1618.T","1619.T","1620.T","1621.T","1622.T","1623.T","1624.T","1625.T","1626.T","1627.T","1628.T","1629.T","1630.T","1631.T","1632.T","1633.T","1306.T"]
d=yf.download(T,start="2008-01-01",auto_adjust=False,progress=False)
d["Close"].to_csv("long_raw.csv")
print(d["Close"].apply(lambda s:s.first_valid_index()).to_string())
